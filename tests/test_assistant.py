import pytest
from fastapi.testclient import TestClient

from column_map.adapters import db
from column_map.app.assistant import generate_draft
from column_map.iface.web import PRODUCT, app
from column_map.ports.model_client import ModelError

client = TestClient(app)


class FakeClient:
    def __init__(self, payload):
        self.payload = payload

    def propose_fields(self, text: str):
        assert text
        return self.payload


def test_generate_draft_keeps_only_known_fields_and_marks_missing():
    payload = {
        "fields": {
            "name": "姓名",
            "mobile": "电话",
            "birthday": "生日",
            "date_format": "mdy",
            "amount_unit": "分",
            "bogus": "忽略我",
        },
        "missing": [{"field": "tier", "reason": "表里没有等级列"}],
        "notes": ["05/06/2026 有歧义，已按 mdy 填"],
    }
    draft = generate_draft("姓名,电话,生日", FakeClient(payload), PRODUCT["ai_fields"], "test-model")
    assert "bogus" not in draft["fields"]
    assert draft["fields"]["date_format"] == "mdy"
    assert draft["fields"]["amount_unit"] == "分"
    assert any("tier" in item for item in draft["missing"])
    assert any("歧义" in note for note in draft["notes"])
    assert draft["needs_review"] is True
    assert "识别 5 个字段" in draft["summary"]


def test_empty_input_is_rejected():
    with pytest.raises(ModelError) as exc:
        generate_draft("  ", FakeClient({"fields": {}}), PRODUCT["ai_fields"])
    assert exc.value.code == "empty_input"


def test_draft_prefill_only_uses_real_headers():
    draft_id = db.store.save_draft(
        {"name": "姓名", "mobile": "电话", "amount_yuan": "金额", "date_format": "mdy", "amount_unit": "分"},
        {"fields": {"name": "姓名", "mobile": "电话", "amount_yuan": "金额", "date_format": "mdy", "amount_unit": "分"}},
    )
    response = client.get(f"/app/mappings/m-contacts/edit?draft={draft_id}")
    assert response.status_code == 200
    assert "已回填 AI 助手草稿" in response.text
    assert "format=mdy" in response.text
    assert "factor=0.01" in response.text


def test_draft_with_fake_header_does_not_override_selection():
    draft_id = db.store.save_draft(
        {"mobile": "不存在的列"},
        {"fields": {"mobile": "不存在的列"}},
    )
    response = client.get(f"/app/mappings/m-contacts/edit?draft={draft_id}")
    assert response.status_code == 200
    assert 'value="不存在的列"' not in response.text
