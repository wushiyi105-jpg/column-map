from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from column_map.app import service
from column_map.app.review import build_context, run_review
from column_map.iface import web
from column_map.seed import CONTACTS_SOURCE


def _fp() -> str:
    from column_map.iface import web
    return web.review_task.config_fingerprint(web.settings_store.ai_config() or {})

ROOT = Path(__file__).resolve().parents[1]


class FakeReviewModel:
    def plan_trace(self, context, history):
        last = history[-1]
        if last["tool"] == "run_context":
            if context["counts"]["problems"]:
                return {"action": "issues", "args": {}, "reason": "存在问题行，先读清单"}
            return {"action": "finish", "args": {}, "reason": "全部通过"}
        if last["tool"] == "issues":
            if context["issues"]:
                first = context["issues"][0]
                return {
                    "action": "issue_context",
                    "args": {"row": first["row"], "target": first["target"]},
                    "reason": "读取第一条阻断问题",
                }
            return {"action": "mapping_basis", "args": {}, "reason": "读取映射依据"}
        if last["tool"] == "issue_context":
            return {"action": "mapping_basis", "args": {}, "reason": "读取映射依据"}
        return {"action": "finish", "args": {}, "reason": "资料足够"}

    def judge_trace(self, context, history):
        first = context["issues"][0] if context["issues"] else None
        citations = [{"source": "metric:问题条数", "label": "问题条数"}]
        if first:
            citations.append({"source": f"issue:{first['row']}:{first['target']}.code", "label": "问题码"})
        return {
            "severity": "high",
            "categories": ["必填缺失", "转换问题"],
            "rationale": "本次运行存在问题行，不能直接交付目标 CSV。",
            "citations": citations,
            "uncertainties": ["业务数据真实性待人工核实"],
        }

    def explain_trace(self, context, history, judgment):
        return {
            "summary": "部分行被挡住，先处理阻断问题再复跑。",
            "points": ["必填缺失行未进入目标 CSV。", "转换问题核对源列格式与映射参数。"],
            "citations": [{"source": "metric:问题行", "label": "问题行"}],
            "uncertainty": "",
        }

    def generate_memo(self, context, history, judgment, explanation):
        if context["counts"]["problems"]:
            body = (
                "一、运行对象：本次映射与源表。\n"
                "二、结果：部分行整行通过，存在问题行。\n"
                "三、阻断：必填缺失与转换问题逐条处理后复跑。\n"
                "四、建议：补源值、核对枚举与单位，未覆盖必填先接线。"
            )
        else:
            body = "一、运行对象：本次映射。\n二、结果：全部通过，建议抽查导出文件后再交付。"
        return {
            "title": "映射运行处置说明（草稿）",
            "body": body,
            "citations": [{"source": "metric:问题条数", "label": "问题条数"}],
        }

    def propose_fields(self, text):
        return {"fields": {}}

    def test_connection(self):
        return None


def _contact_run() -> dict:
    run_id = service.run_mapping("m-contacts", CONTACTS_SOURCE, "contacts-2611.csv")
    return service.run_view(run_id)


def _clean_record() -> dict:
    return {
        "id": "run-clean",
        "mapping_id": "m-contacts",
        "mapping_name": "联系人导入 · 每月 CRM",
        "mapping_revision": 1,
        "schema_id": "s-contacts",
        "schema_name": "联系人导入（CRM）",
        "source_name": "clean.csv",
        "source_sha256": "a" * 64,
        "row_count": 1,
        "pass_count": 1,
        "issue_count": 0,
        "output_sha256": "b" * 64,
        "rules": [],
        "schema": {"fields": [{"name": "name", "label": "姓名", "required": True, "kind": "text"}]},
        "issues": [],
    }


def test_build_context_counts_and_excludes_source_and_output():
    record = _contact_run()
    context = build_context(record)
    assert context["counts"]["problems"] > 0
    assert context["counts"]["total_rows"] == record["row_count"]
    dumped = json.dumps(context, ensure_ascii=False)
    assert "source_text" not in dumped
    assert "output_csv" not in dumped
    assert record["source_name"] in dumped


def test_run_review_uses_tool_results_and_injects_pending_notice():
    review = run_review(_contact_run(), FakeReviewModel(), model_label="fake")
    assert review["counts"]["problems"] > 0
    assert [step["tool"] for step in review["tool_trace"]] == [
        "run_context",
        "issues",
        "issue_context",
        "mapping_basis",
        "finish",
    ]
    assert review["judgment"]["severity"] == "high"
    assert any(item["source"].startswith("issue:") for item in review["judgment"]["citations"])
    assert "待核实" in review["memo"]["body"]
    assert "核验边界" in review["memo"]["body"]


def test_clean_record_finishes_after_context_without_pending_notice():
    review = run_review(_clean_record(), FakeReviewModel(), model_label="fake")
    assert [step["tool"] for step in review["tool_trace"]] == ["run_context", "finish"]
    assert review["counts"]["problems"] == 0
    assert "待核实：" not in review["memo"]["body"]
    assert "核验边界" in review["memo"]["body"]


def test_review_page_save_conflict_and_markdown(tmp_path, monkeypatch):
    web.settings_store.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(web, "build_model_client", lambda config: FakeReviewModel())
    client = TestClient(web.app)

    record = _contact_run()
    consent = client.get(f"/app/runs/{record['id']}/review")
    assert consent.status_code == 200
    assert "复核前确认" in consent.text

    response = client.post(
        f"/app/runs/{record['id']}/review",
        data={"confirm_send": "1", "config_fingerprint": _fp()},
        follow_redirects=False,
    )
    assert response.status_code == 303
    review_id = response.headers["location"].rsplit("/", 1)[-1]

    page = client.get(f"/app/reviews/{review_id}")
    assert page.status_code == 200
    assert "高风险" in page.text
    assert "工具轨迹" in page.text
    assert "处置说明" in page.text

    body = "人工复核：先补齐必填缺失行，再核对日期与枚举后复跑。"
    saved = client.post(
        f"/app/reviews/{review_id}/memo",
        data={
            "memo_body": body,
            "expected_revision": "1",
        },
        follow_redirects=False,
    )
    assert saved.status_code == 303
    page = client.get(f"/app/reviews/{review_id}?saved=1")
    assert "处置说明已保存" in page.text
    assert body in page.text

    stale = client.post(
        f"/app/reviews/{review_id}/memo",
        data={
            "memo_body": "旧页面这次编辑不能丢。",
            "expected_revision": "1",
        },
        follow_redirects=False,
    )
    assert stale.status_code == 409
    assert "旧页面这次编辑不能丢" in stale.text
    assert "可直接再次保存" in stale.text
    assert 'name="expected_revision" value="2"' in stale.text

    recovered = client.post(
        f"/app/reviews/{review_id}/memo",
        data={
            "memo_body": "旧页面这次编辑不能丢。",
            "expected_revision": "2",
        },
        follow_redirects=False,
    )
    assert recovered.status_code == 303

    exported = client.get(f"/app/reviews/{review_id}.md")
    assert exported.status_code == 200
    assert "旧页面这次编辑不能丢" in exported.text
    assert "metric:问题条数" in exported.text


class FeedbackModel(FakeReviewModel):
    """同一条任务里按上一步工具的真实返回值改选动作。"""

    def plan_trace(self, context, history):
        last = history[-1]
        if last["tool"] == "run_context":
            return {"action": "issues", "args": {}, "reason": "先读问题清单"}
        if last["tool"] == "issues":
            if last.get("error"):
                return {"action": "finish", "args": {}, "reason": "问题清单读取失败，停止并请人工确认"}
            items = last.get("result", {}).get("items") or []
            if items:
                return {
                    "action": "issue_context",
                    "args": {"row": items[0]["row"], "target": items[0]["target"]},
                    "reason": "读到问题，继续看第一条明细",
                }
            return {"action": "finish", "args": {}, "reason": "工具返回没有问题，结束"}
        return {"action": "finish", "args": {}, "reason": "资料足够"}


def test_same_planner_branches_on_controlled_tool_result(monkeypatch):
    from column_map.app import review as review_mod

    record = _contact_run()
    real = review_mod.execute_tool
    mode = {"value": "dirty"}

    def controlled(name, args, context):
        if name == "issues":
            if mode["value"] == "error":
                raise review_mod.ReviewError("问题清单暂时不可读")
            if mode["value"] == "clean":
                return {"items": [], "count": 0, "by_code": {}, "summary": "本次没有问题行"}
        return real(name, args, context)

    monkeypatch.setattr(review_mod, "execute_tool", controlled)
    model = FeedbackModel()

    dirty = run_review(record, model, model_label="fake")
    assert dirty["tool_trace"][1]["tool"] == "issues"
    assert dirty["tool_trace"][2]["tool"] == "issue_context"
    assert dirty["tool_trace"][2]["args"]["row"] == dirty["tool_trace"][1]["result"]["items"][0]["row"]

    mode["value"] = "clean"
    clean = run_review(record, model, model_label="fake")
    assert clean["tool_trace"][1]["result"]["count"] == 0
    assert clean["tool_trace"][2]["tool"] == "finish"

    mode["value"] = "error"
    failed = run_review(record, model, model_label="fake")
    assert failed["tool_trace"][1]["tool"] == "issues"
    assert "不可读" in failed["tool_trace"][1]["error"]
    assert failed["tool_trace"][2]["tool"] == "finish"
    assert "读取失败" in failed["tool_trace"][2]["summary"]
