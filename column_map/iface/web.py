"""FastAPI + Jinja 页面装配：导入、接线编辑、试跑、运行与下载。"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from column_map.adapters.db import init_db, store
from column_map.adapters.model_api import OpenAICompatibleClient
from column_map.app import review_task
from column_map.app.assistant import generate_draft
from column_map.app.review import review_markdown
from column_map.app.service import (
    configure_store,
    create_mapping,
    dashboard,
    errors_csv,
    mapping_view,
    preview,
    recipe_json,
    run_mapping,
    run_view,
    save_mapping,
    target_csv,
)
from column_map.domain.errors import DomainError
from column_map.domain.runner import rule_from_form
from column_map.domain.source import read_source
from column_map.domain.transform import TRANSFORMS, describe, parse_params
from column_map.iface.config import PRODUCT
from column_map.iface.settings_store import SettingsError, SettingsStore
from column_map.ports.model_client import ModelClient, ModelError
from column_map.ports.store import RevisionConflict

ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = Path(os.getenv("COLUMN_MAP_SETTINGS", str(ROOT / "data" / "settings.json")))
SLUG = PRODUCT.get("slug") or "column-map"
settings_store = SettingsStore(SETTINGS_PATH, default_unit="行", secret_env="COLUMN_MAP_SECRET")
TEMPLATES = Jinja2Templates(directory=str(ROOT / "templates"))
TEMPLATES.env.globals["config_fingerprint"] = (
    lambda: review_task.config_fingerprint(settings_store.ai_config() or {})
)
TEMPLATES.env.globals["current_destination"] = lambda: review_task.destination_label(settings_store.ai_config() or {})
TEMPLATES.env.globals["current_model"] = lambda: (settings_store.ai_config() or {}).get("model", "")
TEMPLATES.env.globals["p"] = PRODUCT
try:
    _dist_version = __import__("importlib.metadata", fromlist=["version"]).version
    PRODUCT["version"] = _dist_version(PRODUCT.get("slug") or PRODUCT["name"].lower())
except Exception:
    pass

app = FastAPI(title=PRODUCT["name"])
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")
init_db()
configure_store(store)


def load_settings() -> dict[str, Any]:
    return settings_store.read()


def build_model_client(config: dict[str, str]) -> ModelClient:
    return OpenAICompatibleClient(
        config["base_url"],
        config["model"],
        config["api_key"],
        ROOT / "prompts" / f"{SLUG}_extract.md",
    )


def _review_view(
    request: Request, run: dict[str, Any] | None, review: dict[str, Any] | None,
    error: str = "", saved: bool = False, status_code: int = 200,
) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(request, "review.html", {
        "run": run,
        "review": review,
        "ai": settings_store.ai_view(),
        "error": error,
        "saved": saved,
        "destination": review_task.destination_label(settings_store.ai_config() or {}),
    }, status_code=status_code)


def _run_token(run: dict[str, Any]) -> str:
    return str(run.get("created_at") or run.get("id") or "")


def _read_upload(upload: Any) -> str:
    if upload is None or not getattr(upload, "filename", ""):
        return ""
    try:
        raw = upload.file.read()
    finally:
        upload.file.close()
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DomainError(f"文件 {upload.filename} 不是 UTF-8 或 GB18030 文本")


def _source_from_form(form: Any) -> tuple[str, str]:
    text = str(form.get("text") or "").strip()
    upload = form.get("file")
    if getattr(upload, "filename", ""):
        text = _read_upload(upload)
        return text, str(upload.filename)
    return text, str(form.get("source_name") or "粘贴的 CSV")


def _line_rules(form: Any, data: dict[str, Any]) -> list[Any]:
    rules = []
    for field in data.get("field_views", []):
        target = field["name"]
        source = str(form.get(f"source__{target}") or "").strip()
        if not source:
            continue
        transform = str(form.get(f"transform__{target}") or "trim").strip()
        if transform not in TRANSFORMS:
            raise DomainError(f"{field['label']} 的转换不在白名单：{transform}")
        params_raw = str(form.get(f"params__{target}") or "")
        rules.append(rule_from_form(target, source, transform, params_raw))
    return rules


def _not_found(request: Request, message: str = "找不到这个页面。") -> HTMLResponse:
    return TEMPLATES.TemplateResponse(request, "not_found.html", {"message": message}, status_code=404)


def _conflict(request: Request, exc: RevisionConflict, mapping: dict[str, Any]) -> HTMLResponse:
    current = mapping_view(mapping["id"])
    return TEMPLATES.TemplateResponse(
        request,
        "conflict.html",
        {"current": current, "stale_revision": exc.current, "mapping": mapping},
        status_code=409,
    )


def _apply_draft(data: dict[str, Any], draft: dict[str, Any] | None) -> dict[str, Any]:
    """把 AI 候选回填到编辑页；只接受真实存在的表头，其余保留人工选择。"""
    if not draft:
        return data
    fields = draft.get("fields", {})
    by_target = {rule["target"]: rule for rule in data["rules"]}
    headers = data["headers"]
    for target, value in fields.items():
        value = str(value).strip()
        if target in {"date_format", "amount_unit"} or value not in headers:
            continue
        rule = by_target.get(target)
        if rule is None:
            continue
        rule["source"] = value
        rule["source_prefilled"] = True
    birthday = by_target.get("birthday")
    if birthday and str(fields.get("date_format") or "").strip() in {"auto", "ymd", "mdy", "dmy"}:
        birthday["params"] = {"format": str(fields["date_format"]).strip()}
    amount = by_target.get("amount_yuan")
    unit = str(fields.get("amount_unit") or "").strip()
    if amount and unit == "分":
        amount["transform"] = "unit"
        amount["params"] = {"factor": "0.01", "decimals": 2}
    elif amount and unit == "元":
        amount["transform"] = "decimal"
        amount["params"] = {"decimals": 2}
    for rule in data["rules"]:
        rule["describe"] = describe(rule["transform"], rule["params"])
        rule["params_raw"] = _params_raw(rule["transform"], rule["params"])
    data["draft_id"] = draft.get("id", "")
    data["draft_applied"] = True
    return data


def _params_raw(transform: str, params: dict[str, Any]) -> str:
    if transform in ("date", "datetime"):
        return f"format={params.get('format', 'auto')}"
    if transform == "unit":
        return f"factor={params.get('factor', '0.01')}; decimals={params.get('decimals', 2)}"
    if transform == "decimal":
        return f"decimals={params.get('decimals', 2)}"
    if transform == "enum":
        return "map=" + "|".join(f"{key}:{value}" for key, value in params.get("map", {}).items())
    if transform == "split":
        return f"sep={params.get('sep', '-')}; index={params.get('index', 0)}"
    return ""


@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    data = dashboard()
    current = data["current"]
    sample = None
    if current and current.get("latest_run"):
        sample = run_view(current["latest_run"]["id"])
    return TEMPLATES.TemplateResponse(request, "landing.html", {"data": data, "current": current, "sample": sample})


@app.get("/app", response_class=HTMLResponse)
def workbench(request: Request):
    data = dashboard()
    current = data["current"]
    view = None
    preview_data = None
    if current:
        view = mapping_view(current["id"])
        if current.get("latest_run"):
            preview_data = run_view(current["latest_run"]["id"])
    return TEMPLATES.TemplateResponse(
        request,
        "workbench.html",
        {"data": data, "current": view, "run": preview_data},
    )


@app.get("/app/mappings", response_class=HTMLResponse)
def mappings_page(request: Request):
    return TEMPLATES.TemplateResponse(request, "mappings.html", {"data": dashboard()})


@app.get("/app/schemas", response_class=HTMLResponse)
def schemas_page(request: Request):
    return TEMPLATES.TemplateResponse(
        request,
        "schemas.html",
        {"schemas": store.list_schemas()},
    )


@app.get("/app/mappings/{mapping_id}", response_class=HTMLResponse)
def mapping_detail(request: Request, mapping_id: str):
    data = mapping_view(mapping_id)
    if data is None:
        return _not_found(request, "找不到这份映射。")
    runs = store.list_runs(limit=10, mapping_id=mapping_id)
    return TEMPLATES.TemplateResponse(
        request,
        "mapping.html",
        {"mapping": data, "runs": runs, "error": request.query_params.get("error", "")},
    )


@app.get("/app/mappings/{mapping_id}/edit", response_class=HTMLResponse)
def mapping_edit(request: Request, mapping_id: str):
    data = mapping_view(mapping_id)
    if data is None:
        return _not_found(request, "找不到这份映射。")
    data = _apply_draft(data, store.get_draft(request.query_params.get("draft", "")))
    return TEMPLATES.TemplateResponse(request, "mapping_edit.html", {"mapping": data, "error": ""})


@app.post("/app/mappings/{mapping_id}", response_class=HTMLResponse)
async def mapping_save(request: Request, mapping_id: str):
    data = mapping_view(mapping_id)
    if data is None:
        return _not_found(request, "找不到这份映射。")
    form = await request.form()
    try:
        base_revision = int(str(form.get("base_revision") or data["revision"]))
        if base_revision != data["revision"]:
            return _conflict(request, RevisionConflict(data["revision"]), data)
        rules = _line_rules(form, data)
        new_revision = save_mapping(
            mapping_id,
            base_revision,
            name=str(form.get("name") or data["name"]),
            rules=rules,
            note=str(form.get("note") or ""),
        )
    except RevisionConflict as exc:
        return _conflict(request, exc, data)
    except (DomainError, ValueError) as exc:
        return TEMPLATES.TemplateResponse(
            request,
            "mapping_edit.html",
            {"mapping": data, "error": str(exc)},
            status_code=400,
        )
    return RedirectResponse(f"/app/mappings/{mapping_id}?saved={new_revision}", status_code=303)


@app.get("/app/mappings/{mapping_id}/run", response_class=HTMLResponse)
def run_form(request: Request, mapping_id: str):
    data = mapping_view(mapping_id)
    if data is None:
        return _not_found(request, "找不到这份映射。")
    return TEMPLATES.TemplateResponse(
        request,
        "run_new.html",
        {"mapping": data, "text": data["sample_text"], "source_name": data["source_name"], "error": ""},
    )


@app.post("/app/mappings/{mapping_id}/preview", response_class=HTMLResponse)
async def run_preview(request: Request, mapping_id: str):
    data = mapping_view(mapping_id)
    if data is None:
        return _not_found(request, "找不到这份映射。")
    form = await request.form()
    text, source_name = _source_from_form(form)
    try:
        result = preview(mapping_id, text, limit=5)
    except DomainError as exc:
        return TEMPLATES.TemplateResponse(
            request,
            "run_new.html",
            {"mapping": data, "text": text, "source_name": source_name, "error": str(exc)},
            status_code=400,
        )
    return TEMPLATES.TemplateResponse(
        request,
        "run_preview.html",
        {"mapping": data, "preview": result, "text": text, "source_name": source_name},
    )


@app.post("/app/mappings/{mapping_id}/run")
async def run_submit(request: Request, mapping_id: str):
    data = mapping_view(mapping_id)
    if data is None:
        return _not_found(request, "找不到这份映射。")
    form = await request.form()
    text, source_name = _source_from_form(form)
    try:
        run_id = run_mapping(mapping_id, text, source_name)
    except DomainError as exc:
        return TEMPLATES.TemplateResponse(
            request,
            "run_new.html",
            {"mapping": data, "text": text, "source_name": source_name, "error": str(exc)},
            status_code=400,
        )
    return RedirectResponse(f"/app/runs/{run_id}", status_code=303)


@app.get("/app/runs", response_class=HTMLResponse)
def runs_page(request: Request):
    return TEMPLATES.TemplateResponse(
        request,
        "runs.html",
        {"runs": store.list_runs(limit=30), "current": request.query_params.get("mapping", "")},
    )


@app.get("/app/runs/{run_id}", response_class=HTMLResponse)
def run_detail(request: Request, run_id: str):
    data = run_view(run_id)
    if data is None:
        return _not_found(request, "找不到这次运行。")
    return TEMPLATES.TemplateResponse(
        request,
        "run.html",
        {"run": data, "rerun": request.query_params.get("rerun", "")},
    )


@app.get("/app/runs/{run_id}/export/target.csv", response_class=PlainTextResponse)
def export_target(run_id: str):
    data = run_view(run_id)
    if data is None:
        return PlainTextResponse("运行不存在", status_code=404)
    return PlainTextResponse(
        target_csv(data),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{run_id}-target.csv"'},
    )


@app.get("/app/runs/{run_id}/export/errors.csv", response_class=PlainTextResponse)
def export_errors(run_id: str):
    data = run_view(run_id)
    if data is None:
        return PlainTextResponse("运行不存在", status_code=404)
    return PlainTextResponse(
        errors_csv(data),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{run_id}-errors.csv"'},
    )


@app.get("/app/runs/{run_id}/export/recipe.json", response_class=PlainTextResponse)
def export_recipe(run_id: str):
    data = run_view(run_id)
    if data is None:
        return PlainTextResponse("运行不存在", status_code=404)
    return PlainTextResponse(
        recipe_json(data),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{run_id}-recipe.json"'},
    )


@app.get("/app/runs/{run_id}/review", response_class=HTMLResponse)
def review_page(request: Request, run_id: str):
    run = run_view(run_id)
    if run is None:
        return _not_found(request, "找不到这次运行。")
    return _review_view(request, run, None)


def _save_completed_review(state: dict[str, Any]) -> str:
    if state.get("review_id"):
        return str(state["review_id"])
    review_id = f"review-{state['task_id']}"
    if store.get_review(review_id) is None:
        store.save_review({"source_run_id": state["run_id"], "revision": 1}, state["result"], review_id)
    expected = int(state["version"])
    state["version"] = expected + 1
    state["review_id"] = review_id
    review_task.save_task(state, expected)
    return review_id


def _drive_task(state: dict[str, Any], run: dict[str, Any], config: dict[str, str]) -> dict[str, Any]:
    def save(st: dict[str, Any], expected: int) -> None:
        review_task.save_task(st, expected)

    state = review_task.drive(state, run, build_model_client(config), config, save)
    if state["status"] == "done":
        _save_completed_review(state)
        return state
    expected = int(state["version"])
    state["version"] = expected + 1
    review_task.save_task(state, expected)
    return state


@app.post("/app/runs/{run_id}/review")
def review_run(request: Request, run_id: str, confirm_send: str = Form(""), config_fingerprint: str = Form("")):
    run = run_view(run_id)
    if run is None:
        return _not_found(request, "找不到这次运行。")
    if confirm_send != "1":
        return _review_view(request, run, None, error="请先勾选确认发送范围，再让模型复核。", status_code=400)
    config = settings_store.ai_config()
    if config is None or config_fingerprint != review_task.config_fingerprint(config):
        return PlainTextResponse("确认页已过期；请重新打开确认页后再发送。", status_code=409)
    if config is None:
        return _review_view(
            request, run, None,
            error="尚未保存完整的 Base URL、模型名和 Key；请先到模型设置，或继续手工核对。",
        )
    token = _run_token(run)
    state = review_task.new_task(run, config, f"review:{run_id}:{token}", token)
    state, _created = review_task.create_task(state)
    if state["status"] == "done" and state.get("review_id"):
        return RedirectResponse(f"/app/reviews/{state['review_id']}", status_code=303)
    state = _drive_task(state, run, config)
    if state["status"] == "done":
        review_id = _save_completed_review(state)
        return RedirectResponse(f"/app/reviews/{review_id}", status_code=303)
    return RedirectResponse(f"/app/review-tasks/{state['task_id']}", status_code=303)


@app.get("/app/review-tasks/{task_id}", response_class=HTMLResponse)
def review_task_page(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is None:
        return _not_found(request, "找不到这个复核任务。")
    run = run_view(str(state.get("run_id", "")))
    return TEMPLATES.TemplateResponse(request, "review_task.html", {
        "task": state, "run": run, "ai": settings_store.ai_view(), "error": "",
        "destination": state.get("destination", ""),
    })

@app.post("/app/review-tasks/{task_id}/advance")
def review_task_advance(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is None:
        return RedirectResponse("/app/mappings", status_code=303)
    if state["status"] == "done" and not state.get("review_id"):
        _save_completed_review(state)
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    run = run_view(str(state.get("run_id", "")))
    config = settings_store.ai_config()
    if run is None or config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["status"] in ("done", "cancelled"):
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["source_version"] != _run_token(run):
        expected = int(state["version"])
        state["version"] = expected + 1
        state["status"] = "stale"
        state["last_error"] = "源运行在任务开始后发生变化；请重新发起复核"
        review_task.save_task(state, expected)
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["status"] in ("paused", "failed"):
        expected = int(state["version"])
        state["version"] = expected + 1
        state["status"] = "running"
        state["last_error"] = ""
        state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
        review_task.save_task(state, expected)
    state = _drive_task(state, run, config)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)

@app.post("/app/review-tasks/{task_id}/cancel")
def review_task_cancel(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is not None:
        try:
            review_task.cancel_task(state, int(state["version"]))
        except review_task.TaskConflict:
            pass
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)

@app.post("/app/review-tasks/{task_id}/resume")
def review_task_resume(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is None:
        return RedirectResponse("/app/mappings", status_code=303)
    config = settings_store.ai_config()
    if config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if review_task.config_fingerprint(config) != state["config_fingerprint"]:
        return TEMPLATES.TemplateResponse(request, "review_task.html", {
            "task": state, "run": run_view(str(state.get("run_id", ""))),
            "ai": settings_store.ai_view(),
            "error": "模型目的地或模型名已改变；请确认新目的地后再继续。",
            "destination": state.get("destination", ""),
        }, status_code=409)
    expected = int(state["version"])
    state["version"] = expected + 1
    state["status"] = "running"
    state["last_error"] = ""
    state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
    review_task.save_task(state, expected)
    run = run_view(str(state.get("run_id", "")))
    if run is not None:
        state = _drive_task(state, run, config)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)

@app.post("/app/review-tasks/{task_id}/reconfirm")
def review_task_reconfirm(request: Request, task_id: str, config_fingerprint: str = Form("")):
    state = review_task.get_task(task_id)
    if state is None:
        return RedirectResponse("/app/mappings", status_code=303)
    config = settings_store.ai_config()
    if config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    state["config_fingerprint"] = review_task.config_fingerprint(config)
    state["destination"] = review_task.destination_label(config)
    state["model_label"] = config["model"]
    if state["status"] != "config_changed":
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if config_fingerprint != review_task.config_fingerprint(config):
        return PlainTextResponse("确认页已过期；请重新打开任务页后再确认。", status_code=409)
    expected = int(state["version"])
    state["version"] = expected + 1
    state["status"] = "running"
    state["last_error"] = ""
    state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
    review_task.save_task(state, expected)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)


@app.get("/app/reviews/{review_id}.md", response_class=PlainTextResponse)
def review_export_md(review_id: str):
    review = store.get_review(review_id)
    if review is None:
        return PlainTextResponse("AI 复核记录不存在", status_code=404)
    return PlainTextResponse(
        review_markdown(review),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{review_id}.md"'},
    )


@app.get("/app/reviews/{review_id}", response_class=HTMLResponse)
def review_detail(request: Request, review_id: str, saved: int = 0):
    review = store.get_review(review_id)
    if review is None:
        return _not_found(request, "找不到这份 AI 复核。")
    run = run_view(str(review["result"].get("source_run_id", "")))
    if run is None:
        return _not_found(request, "原运行记录不存在。")
    return _review_view(request, run, review, saved=bool(saved))


@app.post("/app/reviews/{review_id}/memo")
def review_save_memo(
    request: Request, review_id: str, memo_body: str = Form(""), expected_revision: int = Form(...),
):
    review = store.get_review(review_id)
    if review is None:
        return _not_found(request, "找不到这份 AI 复核。")
    body = memo_body.strip()
    if not body:
        return _review_view(request, None, review, error="处置说明不能为空。", status_code=400)
    result = review["result"]
    result["memo"]["body"] = body[:6000]
    result["memo"]["edited_at"] = datetime.now(timezone.utc).isoformat()
    result["revision"] = int(result.get("revision", 1)) + 1
    try:
        store.update_review(review_id, expected_revision, review["fields"], result)
    except RevisionConflict as exc:
        current = store.get_review(review_id)
        if current is None:
            return _not_found(request, "找不到这份 AI 复核。")
        run = run_view(str(current["result"].get("source_run_id", "")))
        current["result"]["memo"]["body"] = body[:6000]
        return _review_view(
            request, run, current,
            error=f"{exc}；你刚才的编辑已保留，可直接再次保存。",
            status_code=409,
        )
    return RedirectResponse(f"/app/reviews/{review_id}?saved=1", status_code=303)


@app.get("/app/imports/new", response_class=HTMLResponse)
def import_page(request: Request):
    return TEMPLATES.TemplateResponse(
        request,
        "import.html",
        {"schemas": store.list_schemas(), "text": PRODUCT["sample_text"], "error": ""},
    )


@app.post("/app/imports/preview", response_class=HTMLResponse)
async def import_preview(request: Request):
    form = await request.form()
    text, source_name = _source_from_form(form)
    try:
        table = read_source(text)
    except DomainError as exc:
        return TEMPLATES.TemplateResponse(
            request,
            "import.html",
            {"schemas": store.list_schemas(), "text": text, "error": str(exc)},
            status_code=400,
        )
    return TEMPLATES.TemplateResponse(
        request,
        "import_preview.html",
        {
            "schemas": store.list_schemas(),
            "headers": table.headers,
            "duplicates": table.duplicates,
            "notes": table.notes,
            "rows": table.rows[:5],
            "source_rows": table.source_rows[:5],
            "row_count": table.row_count,
            "text": text,
            "source_name": source_name,
            "schema_id": str(form.get("schema_id") or "s-contacts"),
            "name": str(form.get("name") or ""),
        },
    )


@app.post("/app/mappings")
async def mapping_create(request: Request):
    form = await request.form()
    text = str(form.get("text") or "")
    try:
        mapping_id = create_mapping(
            str(form.get("name") or ""),
            str(form.get("schema_id") or "s-contacts"),
            str(form.get("source_name") or "粘贴的 CSV"),
            text,
        )
    except DomainError as exc:
        table = None
        try:
            table = read_source(text)
        except DomainError:
            pass
        return TEMPLATES.TemplateResponse(
            request,
            "import_preview.html",
            {
                "schemas": store.list_schemas(),
                "headers": table.headers if table else [],
                "duplicates": table.duplicates if table else [],
                "notes": table.notes if table else [],
                "rows": table.rows[:5] if table else [],
                "source_rows": table.source_rows[:5] if table else [],
                "row_count": table.row_count if table else 0,
                "text": text,
                "source_name": str(form.get("source_name") or ""),
                "schema_id": str(form.get("schema_id") or "s-contacts"),
                "name": str(form.get("name") or ""),
                "error": str(exc),
            },
            status_code=400,
        )
    return RedirectResponse(f"/app/mappings/{mapping_id}/edit", status_code=303)


@app.get("/app/assistant")
def assistant_page(request: Request):
    mapping_id = request.query_params.get("mapping", "m-contacts")
    return TEMPLATES.TemplateResponse(
        request,
        "assistant.html",
        {
            "ai": settings_store.ai_view(),
            "text": "",
            "proposal": None,
            "draft_id": "",
            "mapping_id": mapping_id,
            "error": "",
        },
    )


@app.post("/app/assistant")
def assistant_run(request: Request, text: str = Form(""), mapping_id: str = Form("m-contacts")):
    ai = settings_store.ai_view()
    try:
        config = settings_store.ai_config()
        if config is None:
            raise SettingsError("尚未保存完整的 Base URL、模型名和 Key")
        draft = generate_draft(text, build_model_client(config), PRODUCT["ai_fields"], config["model"])
        draft_id = store.save_draft(
            {k: v for k, v in draft["fields"].items() if k in {f["name"] for f in PRODUCT["ai_fields"]}}, draft
        )
        draft["draft_id"] = draft_id
    except (SettingsError, ModelError) as exc:
        message = exc.message if isinstance(exc, ModelError) else str(exc)
        return TEMPLATES.TemplateResponse(
            request,
            "assistant.html",
            {"ai": ai, "text": text, "proposal": None, "draft_id": "", "mapping_id": mapping_id, "error": message},
        )
    return TEMPLATES.TemplateResponse(
        request,
        "assistant.html",
        {
            "ai": ai,
            "text": text,
            "proposal": draft,
            "draft_id": draft["draft_id"],
            "mapping_id": mapping_id,
            "error": "",
        },
    )


@app.get("/app/me", response_class=HTMLResponse)
def me(request: Request):
    return TEMPLATES.TemplateResponse(request, "me.html", {"settings": load_settings()})


@app.get("/app/settings")
def settings_page(request: Request, saved: int = 0):
    return TEMPLATES.TemplateResponse(
        request,
        "settings.html",
        {"settings": load_settings(), "ai": settings_store.ai_view(), "saved": bool(saved)},
    )


@app.post("/app/settings")
def save_profile(display_name: str = Form("本机用户"), unit: str = Form("行")):
    settings_store.save_profile(display_name, unit)
    return RedirectResponse("/app/settings?saved=1", status_code=303)


@app.get("/app/settings/ai")
def ai_settings_page(request: Request, saved: int = 0):
    return TEMPLATES.TemplateResponse(
        request,
        "settings_ai.html",
        {"ai": settings_store.ai_view(), "error": "", "saved": bool(saved)},
    )


@app.post("/app/settings/ai")
def save_ai(base_url: str = Form(""), model: str = Form(""), api_key: str = Form("")):
    settings_store.save_ai(base_url, model, api_key)
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.post("/app/settings/ai/test")
def test_ai(request: Request):
    config = settings_store.ai_config()
    if config is None:
        return TEMPLATES.TemplateResponse(
            request,
            "settings_ai.html",
            {"ai": settings_store.ai_view(), "error": "先保存 Base URL、模型名和 Key，再测试", "saved": False},
        )
    try:
        build_model_client(config).test_connection()
    except (ModelError, SettingsError) as exc:
        message = exc.message if isinstance(exc, ModelError) else str(exc)
        settings_store.mark_test(False, message)
        return TEMPLATES.TemplateResponse(
            request,
            "settings_ai.html",
            {"ai": settings_store.ai_view(), "error": message, "saved": False},
        )
    settings_store.mark_test(True)
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.post("/app/settings/ai/delete-key")
def delete_ai_key():
    settings_store.delete_key()
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.get("/app/records")
def legacy_records():
    return RedirectResponse("/app/runs", status_code=307)


@app.get("/app/records/{record_id}")
def legacy_record(record_id: str):
    return RedirectResponse(f"/app/runs/{record_id}", status_code=307)


@app.get("/app/run")
def legacy_run():
    return RedirectResponse("/app/imports/new", status_code=307)


@app.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    return TEMPLATES.TemplateResponse(request, "help.html", {})


@app.get("/health", response_class=JSONResponse)
def health():
    data = dashboard()
    latest = data["runs"][0] if data["runs"] else None
    return {
        "status": "ok",
        "version": "0.1.11",
        "mappings": data["totals"]["mapping_count"],
        "runs": data["totals"]["run_count"],
        "last_run_rows": latest["row_count"] if latest else 0,
    }


@app.exception_handler(404)
def handle_404(request: Request, exc: Any):  # pragma: no cover - 框架级兜底
    return _not_found(request)


__all__ = ["app", "settings_store", "parse_params"]

