import pytest

from column_map.adapters import db
from column_map.domain.errors import DomainError
from column_map.domain.models import Rule
from column_map.domain.runner import execute, preview_text, validate_rules
from column_map.domain.source import read_source
from column_map.seed import CONTACTS_SOURCE, SEED_MAPPINGS


def _rules() -> list[Rule]:
    return [Rule(**item) for item in SEED_MAPPINGS[0]["rules"]]


def _run():
    schema = db.store.get_schema_model("s-contacts")
    table = read_source(CONTACTS_SOURCE)
    result = execute(schema, table.headers, table.rows, table.source_rows, _rules())
    return table, result


def test_seed_run_counts_and_row_numbers_are_exact():
    table, result = _run()
    assert table.row_count == 12
    assert result.total_rows == 12
    assert result.pass_rows == 7
    assert result.issue_rows == 5
    assert len(result.issues) == 6
    assert {issue.source_row for issue in result.issues} == {4, 5, 7, 10, 13}
    codes = {(issue.source_row, issue.code) for issue in result.issues}
    assert (4, "date_ambiguous") in codes
    assert (4, "required_empty") in codes
    assert (5, "date_invalid") in codes
    assert (7, "enum_unknown") in codes
    assert (10, "unit_invalid") in codes
    assert (13, "required_empty") in codes


def test_output_columns_and_first_row():
    _, result = _run()
    lines = result.output_csv.strip().split("\n")
    assert lines[0] == "name,mobile,birthday,province,city,amount_yuan,tier"
    assert lines[1] == "张三,13800000001,2026-01-02,四川省,成都市,1280.00,A"
    assert len(lines) == 8  # 表头 + 7 行通过


def test_same_mapping_twice_is_byte_identical():
    _, first = _run()
    _, second = _run()
    assert first.output_csv == second.output_csv
    assert first.output_sha256 == second.output_sha256
    assert first.errors_csv == second.errors_csv


def test_optional_empty_field_is_allowed_but_required_is_not():
    schema = db.store.get_schema_model("s-contacts")
    rules = _rules()
    text = "姓名,电话,电话,生日,地址,金额,等级\n测试,,,2026-01-01,四川省-成都市,,金卡\n"
    table = read_source(text)
    result = execute(schema, table.headers, table.rows, table.source_rows, rules)
    assert result.pass_rows == 0
    assert [issue.code for issue in result.issues] == ["required_empty"]
    assert result.issues[0].target == "mobile"


def test_one_source_column_can_feed_two_targets():
    schema = db.store.get_schema_model("s-contacts")
    rules = _rules()
    validate_rules(schema, list(read_source(CONTACTS_SOURCE).headers), rules)
    targets = [rule.target for rule in rules if rule.source == "地址"]
    assert targets == ["province", "city"]


def test_validate_rules_rejects_bad_mappings():
    schema = db.store.get_schema_model("s-contacts")
    headers = read_source(CONTACTS_SOURCE).headers
    with pytest.raises(DomainError, match="源列"):
        validate_rules(schema, headers, [Rule("name", "不存在的列", "trim", {})])
    with pytest.raises(DomainError, match="目标字段"):
        validate_rules(schema, headers, [Rule("nope", "姓名", "trim", {})])
    with pytest.raises(DomainError, match="重复"):
        validate_rules(schema, headers, [Rule("name", "姓名", "trim", {}), Rule("name", "姓名", "trim", {})])
    with pytest.raises(DomainError, match="必填"):
        validate_rules(schema, headers, [Rule("name", "姓名", "trim", {})])


def test_preview_uses_same_rules_and_limits_rows():
    schema = db.store.get_schema_model("s-contacts")
    preview = preview_text(schema, _rules(), CONTACTS_SOURCE, limit=3)
    assert preview["result"]["total_rows"] == 3
    assert preview["result"]["pass_rows"] == 2
    assert preview["result"]["issue_rows"] == 1
    assert preview["rows"][0]["source_row"] == 2
    assert preview["rows"][0]["ok"] is True
    assert preview["rows"][2]["ok"] is False


def test_preview_rejects_missing_columns_before_reading_rows():
    schema = db.store.get_schema_model("s-contacts")
    with pytest.raises(DomainError, match="源列不存在"):
        preview_text(schema, _rules(), "姓名,电话\n张三,138\n")
