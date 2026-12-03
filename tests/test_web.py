import json

from fastapi.testclient import TestClient

from column_map.iface.web import app
from column_map.seed import CONTACTS_SOURCE

client = TestClient(app)


def test_landing_and_workbench_render_real_seed():
    landing = client.get("/")
    assert landing.status_code == 200
    assert "同一张表" in landing.text
    assert "联系人导入" in landing.text

    app_page = client.get("/app")
    assert app_page.status_code == 200
    assert "源列 → 转换 → 目标列" in app_page.text
    assert "第 4 行" in app_page.text
    assert "date_ambiguous" in app_page.text


def test_mapping_pages_and_revision_history():
    detail = client.get("/app/mappings/m-contacts")
    assert detail.status_code == 200
    assert "联系人导入 · 每月 CRM" in detail.text
    assert "revision 1" in detail.text

    edit = client.get("/app/mappings/m-contacts/edit")
    assert edit.status_code == 200
    assert 'name="source__birthday"' in edit.text
    assert "format=mdy" in edit.text


def test_preview_then_run_and_downloads():
    preview = client.post(
        "/app/mappings/m-contacts/preview",
        data={"text": CONTACTS_SOURCE, "source_name": "contacts-2611.csv"},
    )
    assert preview.status_code == 200
    assert "哪些值能过" in preview.text
    assert "日期有歧义" in preview.text

    run = client.post(
        "/app/mappings/m-contacts/run",
        data={"text": CONTACTS_SOURCE, "source_name": "contacts-2611.csv"},
        follow_redirects=False,
    )
    assert run.status_code == 303
    location = run.headers["location"]
    assert location.startswith("/app/runs/run-")

    detail = client.get(location)
    assert detail.status_code == 200
    assert "revision 1" in detail.text
    assert "错误行" in detail.text
    assert "第 13 行" in detail.text

    target = client.get(f"{location}/export/target.csv")
    assert target.status_code == 200
    assert target.text.startswith("\ufeffname,mobile,birthday")
    assert "张三" in target.text

    errors = client.get(f"{location}/export/errors.csv")
    assert errors.status_code == 200
    assert errors.text.startswith("\ufeff行号,目标字段,错误码")
    assert "required_empty" in errors.text

    recipe = client.get(f"{location}/export/recipe.json")
    assert recipe.status_code == 200
    payload = json.loads(recipe.text)
    assert payload["version"] == "0.1.10"
    assert payload["mapping"]["revision"] == 1
    assert payload["run"]["issue_count"] == 6


def test_saving_mapping_creates_new_revision_and_keeps_old_run():
    response = client.post(
        "/app/mappings/m-contacts",
        data={
            "base_revision": "1",
            "name": "联系人导入 · 修订版",
            "note": "固定生日为 mdy",
            "source__name": "姓名",
            "transform__name": "trim",
            "source__mobile": "电话",
            "transform__mobile": "trim",
            "source__birthday": "生日",
            "transform__birthday": "date",
            "params__birthday": "format=mdy",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "saved=2" in response.headers["location"]

    detail = client.get("/app/mappings/m-contacts")
    assert "revision 2" in detail.text
    assert "固定生日为 mdy" in detail.text

    old_run = client.get("/app/runs/run-261130-a")
    assert "revision 1" in old_run.text


def test_revision_conflict_returns_409():
    response = client.post(
        "/app/mappings/m-contacts",
        data={"base_revision": "0", "name": "抢写", "source__name": "姓名", "transform__name": "trim"},
    )
    assert response.status_code == 409
    assert "版本冲突" in response.text


def test_import_preview_duplicate_headers_and_create_mapping():
    preview = client.post(
        "/app/imports/preview",
        data={"text": CONTACTS_SOURCE, "source_name": "contacts.csv", "schema_id": "s-contacts", "name": "新映射"},
    )
    assert preview.status_code == 200
    assert "电话#2" in preview.text
    assert "发现重复表头" in preview.text

    created = client.post(
        "/app/mappings",
        data={"text": CONTACTS_SOURCE, "source_name": "contacts.csv", "schema_id": "s-contacts", "name": "新映射"},
        follow_redirects=False,
    )
    assert created.status_code == 303
    assert created.headers["location"].endswith("/edit")
    mapping_id = created.headers["location"].split("/")[3]
    assert client.get(f"/app/mappings/{mapping_id}").status_code == 200


def test_health_legacy_redirects_and_404():
    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["version"] == "0.1.10"
    assert health["mappings"] >= 2
    assert client.get("/app/records", follow_redirects=False).headers["location"] == "/app/runs"
    assert client.get("/app/run", follow_redirects=False).headers["location"] == "/app/imports/new"
    missing = client.get("/app/runs/run-nope")
    assert missing.status_code == 404
    assert "没有这张表" in missing.text


def test_settings_save_redirects_and_persists_after_refresh():
    response = client.post(
        "/app/settings",
        data={"display_name": "大钊", "unit": "列"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/app/settings?saved=1"

    saved = client.get("/app/settings?saved=1")
    assert saved.status_code == 200
    assert "设置已保存" in saved.text
    assert 'value="大钊"' in saved.text
    assert 'value="列"' in saved.text

    refreshed = client.get("/app/settings")
    assert refreshed.status_code == 200
    assert "设置已保存" not in refreshed.text
    assert 'value="大钊"' in refreshed.text
    assert 'value="列"' in refreshed.text


def test_static_css_and_schemas_page():
    assert client.get("/static/app.css").status_code == 200
    schemas = client.get("/app/schemas")
    assert schemas.status_code == 200
    assert "s-contacts" in schemas.text
    assert "必填" in schemas.text

