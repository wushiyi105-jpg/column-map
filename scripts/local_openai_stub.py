"""Local OpenAI-compatible test double for Column Map UI evidence only.

It is NOT a language model. It exercises the real HTTP adapter, tool planning,
judgment, explanation, memo save and revision-conflict paths without a key.
"""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def _review_response(system: str, payload: dict) -> dict | None:
    if "Column Map 映射复核规划器" in system:
        history = payload.get("history") or []
        context = payload.get("context") or {}
        last = history[-1] if history else {}
        if last.get("tool") == "run_context":
            problems = int(((last.get("result") or {}).get("counts") or {}).get("problems", 0))
            action = "issues" if problems else "finish"
        elif last.get("tool") == "issues":
            issues = context.get("issues") or []
            if issues:
                first = issues[0]
                return {"action": "issue_context", "args": {"row": first["row"], "target": first["target"]},
                        "reason": "读取第一条阻断问题"}
            action = "mapping_basis"
        elif last.get("tool") == "issue_context":
            action = "mapping_basis"
        else:
            action = "finish"
        return {"action": action, "args": {}, "reason": f"根据 {last.get('tool')} 的真实返回继续"}
    if "Column Map 映射影响判断" in system:
        context = payload.get("context") or {}
        counts = context.get("counts") or {}
        issues = context.get("issues") or []
        first = issues[0] if issues else None
        citations = [{"source": "metric:问题条数", "label": "问题条数"}]
        if first:
            citations.append({"source": f"issue:{first['row']}:{first['target']}.code", "label": "问题码"})
        return {
            "severity": "high" if counts.get("problems") else "none",
            "categories": ["必填缺失", "转换问题"],
            "rationale": (
                f"共 {counts.get('total_rows', 0)} 行，{counts.get('pass_rows', 0)} 行通过，"
                f"{counts.get('issue_rows', 0)} 行有问题，共 {counts.get('issue_entries', 0)} 条；不能直接交付目标 CSV。"
            ),
            "citations": citations,
            "uncertainties": ["业务数据真实性待人工核实", "未重读源表文件内容"],
        }
    if "Column Map 映射结果解释" in system:
        context = payload.get("context") or {}
        counts = context.get("counts") or {}
        return {
            "summary": "部分行被挡住，先处理阻断问题再复跑。",
            "points": [
                f"共 {counts.get('total_rows', 0)} 行：{counts.get('pass_rows', 0)} 行通过，"
                f"{counts.get('issue_rows', 0)} 行有问题，{counts.get('issue_entries', 0)} 条问题。",
                "必填缺失行未进入目标 CSV；转换问题核对源列格式与映射参数。",
            ],
            "citations": [{"source": "metric:问题行", "label": "问题行"}],
            "uncertainty": "",
        }
    if "Column Map 映射运行处置说明" in system:
        context = payload.get("context") or {}
        counts = context.get("counts") or {}
        if counts.get("problems"):
            body = (
                f"一、运行对象：{((context.get('source') or {}).get('name') or '源表')}，运行 {context.get('run_id', '')}。\n"
                f"二、结果：共 {counts.get('total_rows', 0)} 行，{counts.get('pass_rows', 0)} 行通过，"
                f"{counts.get('issue_rows', 0)} 行有问题。\n"
                "三、阻断：必填缺失与转换问题逐条处理后复跑。\n"
                "四、建议：补源值、核对枚举与单位，未覆盖必填先接线，再复跑确认。"
            )
        else:
            body = "一、运行对象：本次映射。\n二、结果：全部通过，建议抽查导出文件后再交付。"
        return {
            "title": "映射运行处置说明（草稿）",
            "body": body,
            "citations": [{"source": "metric:问题条数", "label": "问题条数"}],
        }
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "ColumnMapLocalStub/0.0"
    log_path: Path | None = None

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
            messages = payload.get("messages") or []
            system = next((m.get("content", "") for m in messages if m.get("role") == "system"), "")
            user = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")
        except (json.JSONDecodeError, AttributeError):
            self.send_error(400, "bad json")
            return
        if "只回复 ok" in user:
            content = "ok"
        else:
            try:
                review = _review_response(system, json.loads(user))
            except (json.JSONDecodeError, AttributeError):
                review = None
            content = json.dumps(
                review if review is not None else {"fields": {}, "missing": [], "notes": []},
                ensure_ascii=False,
            )
        body = json.dumps({"choices": [{"message": {"content": content}}]}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as out:
                out.write(json.dumps({"user": user, "returned": json.loads(content)}, ensure_ascii=False) + "\n")

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8801)
    parser.add_argument("--log", default="")
    args = parser.parse_args()
    Handler.log_path = Path(args.log) if args.log else None
    if Handler.log_path:
        Handler.log_path.parent.mkdir(parents=True, exist_ok=True)
        Handler.log_path.write_text("", encoding="utf-8")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
