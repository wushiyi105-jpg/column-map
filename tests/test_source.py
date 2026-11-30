import pytest

from column_map.domain.errors import DomainError
from column_map.domain.source import read_source


def test_duplicate_headers_are_renamed_and_grouped():
    table = read_source("\ufeff姓名,电话,电话\n张三,138,139\n")
    assert table.headers == ["姓名", "电话", "电话#2"]
    assert table.duplicates[0]["header"] == "电话"
    assert table.duplicates[0]["names"] == ["电话", "电话#2"]
    assert table.rows[0]["电话#2"] == "139"
    assert table.source_rows == [2]


def test_short_and_wide_rows_are_explained():
    table = read_source("a,b,c\n1,2\n1,2,3,4\n\n")
    assert table.row_count == 2
    assert table.rows[0] == {"a": "1", "b": "2", "c": ""}
    assert table.rows[1]["c"] == "3"
    assert any("多于表头" in note for note in table.notes)
    assert table.source_rows == [2, 3]


def test_empty_or_header_only_source_is_rejected():
    with pytest.raises(DomainError, match="空的"):
        read_source("   ")
    with pytest.raises(DomainError, match="至少"):
        read_source("a,b\n")


def test_blank_lines_do_not_shift_source_row_numbers():
    table = read_source("a,b\n1,2\n\n3,4\n")
    assert table.source_rows == [2, 4]
