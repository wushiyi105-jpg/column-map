import pytest

from column_map.domain.errors import DomainError, TransformError
from column_map.domain.transform import apply_transform, describe, format_params, parse_params


def test_date_auto_accepts_common_formats():
    params = parse_params("date", "format=auto")
    assert apply_transform("date", params, "2026/01/02") == "2026-01-02"
    assert apply_transform("date", params, "2026-03-04") == "2026-03-04"
    assert apply_transform("date", params, "2026.07.08") == "2026-07-08"
    assert apply_transform("date", params, "20260102") == "2026-01-02"


def test_date_ambiguous_needs_explicit_format():
    params = parse_params("date", "format=auto")
    with pytest.raises(TransformError) as exc:
        apply_transform("date", params, "05/06/2026")
    assert exc.value.code == "date_ambiguous"
    assert "mdy" in exc.value.message and "dmy" in exc.value.message

    assert apply_transform("date", parse_params("date", "format=mdy"), "05/06/2026") == "2026-05-06"
    assert apply_transform("date", parse_params("date", "format=dmy"), "05/06/2026") == "2026-06-05"


def test_date_invalid_and_empty():
    params = parse_params("date", "format=auto")
    with pytest.raises(TransformError) as exc:
        apply_transform("date", params, "2026-13-40")
    assert exc.value.code == "date_invalid"
    with pytest.raises(TransformError) as exc:
        apply_transform("date", params, "")
    assert exc.value.code == "date_empty"


def test_unit_conversion_and_enum_split():
    unit = parse_params("unit", "factor=0.01; decimals=2")
    assert apply_transform("unit", unit, "128000") == "1280.00"
    assert apply_transform("unit", unit, "¥1,280.5") == "12.81"

    enum = parse_params("enum", "map=钻石:DIAMOND|金卡:GOLD")
    assert apply_transform("enum", enum, "金卡") == "GOLD"
    with pytest.raises(TransformError) as exc:
        apply_transform("enum", enum, "银卡")
    assert exc.value.code == "enum_unknown"

    split = parse_params("split", "sep=-; index=1; strip=true")
    assert apply_transform("split", split, "四川省-成都市-武侯区") == "成都市"
    with pytest.raises(TransformError) as exc:
        apply_transform("split", split, "只有一段")
    assert exc.value.code == "split_range"


def test_param_validation_is_strict():
    with pytest.raises(DomainError, match="日期格式"):
        parse_params("date", "format=whatever")
    with pytest.raises(DomainError, match="factor"):
        parse_params("unit", "factor=abc")
    with pytest.raises(DomainError, match="小数位"):
        parse_params("decimal", "decimals=9")
    with pytest.raises(DomainError, match="不接受"):
        parse_params("trim", "sep=-")


def test_params_round_trip_for_edit_form():
    cases = [
        ("date", {"format": "mdy"}),
        ("unit", {"factor": "0.01", "decimals": 2}),
        ("enum", {"map": {"金卡": "A", "银卡": "B"}}),
        ("split", {"sep": "-", "index": 1, "strip": True}),
    ]
    for transform, params in cases:
        assert parse_params(transform, format_params(transform, params)) == params
    assert "金卡→A" in describe("enum", {"map": {"金卡": "A", "银卡": "B"}})
