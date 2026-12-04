"""复核任务：检查点重放、取消、幂等、并发与预算。"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from test_review import FakeReviewModel, _contact_run

from column_map.app import review as review_mod
from column_map.app import review_task
from column_map.ports.model_client import ModelError

CONFIG = {"base_url": "https://api.example.com/v1", "model": "fake-model", "api_key": "sk-test"}


class FlakyModel(FakeReviewModel):
    def __init__(self, fail_times: int = 1) -> None:
        self.fail_times = fail_times
        self.plan_calls = 0

    def plan_trace(self, context, history):
        self.plan_calls += 1
        if self.plan_calls <= self.fail_times:
            raise ModelError("timeout", "模型请求超时")
        return super().plan_trace(context, history)


class CountingModel(FakeReviewModel):
    def __init__(self) -> None:
        self.calls = 0

    def plan_trace(self, context, history):
        self.calls += 1
        return super().plan_trace(context, history)

    def judge_trace(self, context, history):
        self.calls += 1
        return super().judge_trace(context, history)

    def explain_trace(self, context, history, judgment):
        self.calls += 1
        return super().explain_trace(context, history, judgment)

    def generate_memo(self, context, history, judgment, explanation):
        self.calls += 1
        return super().generate_memo(context, history, judgment, explanation)


def _save(state: dict, expected: int) -> None:
    review_task.save_task(state, expected)


def _drive(state: dict, run: dict, client) -> dict:
    state = review_task.drive(state, run, client, CONFIG, _save)
    expected = int(state["version"])
    state["version"] = expected + 1
    review_task.save_task(state, expected)
    return state


def _task(run: dict, key: str) -> dict:
    state = review_task.new_task(run, CONFIG, key, str(run.get("created_at") or ""))
    created, _ = review_task.create_task(state)
    return created


def test_failure_resumes_without_replaying_finished_tool(monkeypatch):
    run = _contact_run()
    executed: list[str] = []
    real = review_mod.execute_tool

    def spy(name, args, context):
        executed.append(name)
        return real(name, args, context)

    monkeypatch.setattr(review_mod, "execute_tool", spy)
    model = FlakyModel(fail_times=1)
    state = _task(run, "resume-key")

    state = _drive(state, run, model)
    assert state["status"] == "paused"
    assert "超时" in state["last_error"]
    assert executed == ["run_context"]
    assert len(state["journal"]) == 1

    state = review_task.resume_task(state)
    state = _drive(state, run, model)
    assert state["status"] == "done"
    # 首步 run_context 只真实执行过一次，恢复时走检查点重放。
    assert executed.count("run_context") == 1
    assert executed == ["run_context", "issues", "issue_context", "mapping_basis"]
    assert model.plan_calls == 5
    assert state["result"]["tool_trace"][-1]["tool"] == "finish"


def test_cancel_stops_before_next_call():
    run = _contact_run()
    state = _task(run, "cancel-key")
    state = _drive(state, run, FlakyModel(fail_times=1))
    cancelled = review_task.cancel_task(state, int(state["version"]))
    model = CountingModel()
    after = _drive(cancelled, run, model)
    assert after["status"] == "cancelled"
    assert model.calls == 0


def test_idempotency_key_reuses_task():
    run = _contact_run()
    first = _task(run, "same-key")
    again, is_new = review_task.create_task(
        review_task.new_task(run, CONFIG, "same-key", str(run.get("created_at") or ""))
    )
    assert is_new is False
    assert again["task_id"] == first["task_id"]


def test_concurrent_checkpoint_single_writer():
    run = _contact_run()
    state = _task(run, "concurrent-key")
    state = review_task.drive(state, run, FlakyModel(fail_times=1), CONFIG, _save)
    expected = int(state["version"])

    def write(mark: str):
        copy = json.loads(json.dumps(state))
        copy["last_error"] = mark
        copy["version"] = expected + 1
        try:
            review_task.save_task(copy, expected)
            return "ok"
        except review_task.TaskConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, ["a", "b"]))
    assert sorted(results) == ["conflict", "ok"]


def test_budget_stops_before_model_call():
    run = _contact_run()
    state = _task(run, "budget-key")
    state["model_calls"] = review_task.MAX_MODEL_CALLS
    model = CountingModel()
    state = _drive(state, run, model)
    assert state["status"] == "paused"
    assert "上限" in state["last_error"]
    assert model.calls == 0


def test_tool_trace_capped_at_five_steps():
    run = _contact_run()
    state = _task(run, "cap-key")
    state = _drive(state, run, FakeReviewModel())
    assert state["status"] == "done"
    trace = state["result"]["tool_trace"]
    assert len(trace) <= 5
    assert max(step["step"] for step in trace) == 5


def test_claim_uses_explicit_execution_owner_not_database_snapshot():
    run = _contact_run()
    state = _task(run, "owner-key")
    review_task.claim_attempt(state, lambda _state, _version: None, owner="worker-a")
    reloaded = dict(review_task.get_task(state["task_id"]) or {})
    try:
        review_task.claim_attempt(reloaded, lambda _state, _version: None, owner="worker-b")
    except review_task.TaskConflict:
        pass
    else:
        raise AssertionError("第二个执行者不应继承数据库中的 owner")

