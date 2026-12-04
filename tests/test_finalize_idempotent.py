"""D4：稳定结果 ID 与真实最终化路径。"""

from __future__ import annotations

from fastapi.testclient import TestClient
from test_review import FakeReviewModel, _contact_run
from test_review_task import FlakyModel, _drive, _task

from column_map.adapters.db import Record, SessionLocal, store
from column_map.app import review_task
from column_map.iface import web


def _review_count() -> int:
    with SessionLocal() as db:
        return len(db.query(Record).filter(Record.kind == "column-review").all())


def test_paused_then_completed_finalizes_one_stable_review():
    run = _contact_run()
    state = _task(run, "finalize-paused")
    state = _drive(state, run, FlakyModel(fail_times=1))
    assert state["status"] == "paused"

    state = review_task.resume_task(state)
    state = _drive(state, run, FakeReviewModel())
    assert state["status"] == "done"

    review_id = web._save_completed_review(state)
    assert review_id == f"review-{state['task_id']}"
    assert store.get_review(review_id) is not None
    assert _review_count() == 1

    # 恢复/重复请求再次进入最终化时，只补链接，不再插第二份结果。
    again = dict(review_task.get_task(state["task_id"]) or {})
    assert again["review_id"] == review_id
    again.pop("review_id", None)
    assert web._save_completed_review(again) == review_id
    assert _review_count() == 1


def test_done_without_reference_is_repaired_by_real_advance_entry():
    run = _contact_run()
    state = _task(run, "finalize-done-missing-ref")
    state["status"] = "done"
    state["result"] = {"source_run_id": run["id"], "revision": 1, "memo": {"title": "t", "body": "b"}}
    expected = int(state["version"])
    state["version"] = expected + 1
    review_task.save_task(state, expected)
    review_id = f"review-{state['task_id']}"
    store.save_review({"source_run_id": run["id"], "revision": 1}, state["result"], review_id)
    assert _review_count() == 1

    client = TestClient(web.app)
    response = client.post(f"/app/review-tasks/{state['task_id']}/advance", follow_redirects=False)
    assert response.status_code == 303
    saved = review_task.get_task(state["task_id"])
    assert saved is not None
    assert saved["review_id"] == review_id
    assert _review_count() == 1

    again = client.post(f"/app/review-tasks/{state['task_id']}/advance", follow_redirects=False)
    assert again.status_code == 303
    assert _review_count() == 1
