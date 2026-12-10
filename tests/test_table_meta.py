"""Tests for the ported TableMeta/ColumnMeta model (M7a).

Verifies business intent: the class-of-type test matches the Vertica catalog OIDs
probed on the live 25.3 cluster (string = char/varchar/long varchar; number =
int/float/numeric; everything else neither), name lookup is case-insensitive,
NOT-NULL is reported only when the driver says the column is not nullable, and the
column-name join preserves order. If the OID grouping were wrong, the escape path
(get_escape_col_query_str) would wrap the wrong columns, so these assertions guard
real downstream behaviour.
"""

import pytest

from vertica2synxdb.migrate.schema.meta.table_meta import ColumnMeta, TableMeta


@pytest.mark.parametrize("oid", [8, 9, 115])
def test_string_class_oids(oid):
    cm = ColumnMeta("c", oid, None, True)
    assert cm.is_string_class_type() is True
    assert cm.is_number_class_type() is False


@pytest.mark.parametrize("oid", [6, 7, 16])
def test_number_class_oids(oid):
    cm = ColumnMeta("c", oid, None, True)
    assert cm.is_number_class_type() is True
    assert cm.is_string_class_type() is False


@pytest.mark.parametrize("oid", [5, 10, 11, 12, 13, 14, 15, 17, 20, 116, 117])
def test_other_oids_are_neither(oid):
    cm = ColumnMeta("c", oid, None, True)
    assert cm.is_string_class_type() is False
    assert cm.is_number_class_type() is False


def test_is_not_nullable_tristate():
    assert ColumnMeta("c", 9, None, False).is_not_nullable() is True   # known NOT NULL
    assert ColumnMeta("c", 9, None, True).is_not_nullable() is False   # nullable
    assert ColumnMeta("c", 9, None, None).is_not_nullable() is False   # unknown


def _sample():
    tm = TableMeta("v2s_m6.rep_sales")
    tm.add_col_meta(ColumnMeta("id", 6, None, False))
    tm.add_col_meta(ColumnMeta("statis_month", 9, None, False))
    tm.add_col_meta(ColumnMeta("amount", 16, None, True))
    return tm


def test_get_col_meta_case_insensitive():
    tm = _sample()
    assert tm.get_col_meta("STATIS_MONTH").get_col_name() == "statis_month"
    assert tm.get_col_meta("Id").get_col_sql_type() == 6


def test_get_col_meta_absent_returns_none():
    assert _sample().get_col_meta("nope") is None


def test_get_col_meta_at_index_and_order():
    tm = _sample()
    assert tm.get_col_meta_at(0).get_col_name() == "id"
    assert tm.get_col_meta_at(2).get_col_name() == "amount"
    assert len(tm.get_cols_meta()) == 3


def test_get_col_names_preserves_order():
    assert _sample().get_col_names() == "id,statis_month,amount"


def test_get_schema_table_name():
    assert _sample().get_schema_table_name() == "v2s_m6.rep_sales"
