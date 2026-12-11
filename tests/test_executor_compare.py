"""Tests for the M8 compare-only SQLExecutor helpers.

find_last_not_null_str_num_column / find_last_n_str_num_column /
is_number_class_type / is_string_class_type — ported from SQLExecutor.java.
No live DB: TableMeta is built directly from ColumnMeta with Vertica OIDs.
"""

from vertica2synxdb.migrate.schema.meta.table_meta import ColumnMeta, TableMeta
from vertica2synxdb.sqlprocess import executor


# Vertica OIDs (see table_meta.py): string {8,9,115}, number {6,7,16}.
STR_OID = 9     # varchar
NUM_OID = 6     # int
DATE_OID = 10   # date (neither string nor number class)

NOT_NULL = False   # DB-API null_ok False == NOT NULL
NULLABLE = True


def _tm(*cols):
    """cols: (name, oid, null_ok) tuples -> TableMeta in that order."""
    tm = TableMeta("s.t")
    for name, oid, null_ok in cols:
        tm.add_col_meta(ColumnMeta(name, oid, None, null_ok))
    return tm


def test_find_last_not_null_returns_true_last_qualifier():
    # Qualifying (not-null str/num): c0 and c2. Fixed behaviour returns the LAST one
    # in table order -> c2 (Java's overwrite bug would have returned c0; see the
    # deliberate-deviation note in executor.find_last_not_null_str_num_column).
    tm = _tm(
        ("c0", NUM_OID, NOT_NULL),
        ("c1", STR_OID, NULLABLE),     # nullable -> excluded
        ("c2", NUM_OID, NOT_NULL),
    )
    assert executor.find_last_not_null_str_num_column(tm) == "c2"


def test_find_last_not_null_skips_nullable_and_non_str_num():
    tm = _tm(
        ("d", DATE_OID, NOT_NULL),     # not-null but date class -> excluded
        ("n", NUM_OID, NULLABLE),      # nullable -> excluded
        ("s", STR_OID, NOT_NULL),      # only qualifier
    )
    assert executor.find_last_not_null_str_num_column(tm) == "s"


def test_find_last_not_null_none_qualifies_returns_empty():
    tm = _tm(("d", DATE_OID, NOT_NULL), ("n", NUM_OID, NULLABLE))
    assert executor.find_last_not_null_str_num_column(tm) == ""


def test_find_last_n_str_num_last_first_order():
    # str/num columns in order: a, b, d. Reverse-walk collects d,b,a; keep first 2.
    tm = _tm(
        ("a", NUM_OID, NULLABLE),
        ("b", STR_OID, NULLABLE),
        ("c", DATE_OID, NULLABLE),     # excluded (neither class)
        ("d", NUM_OID, NULLABLE),
    )
    assert executor.find_last_n_str_num_column(tm, 2) == "d,b"


def test_find_last_n_str_num_nullability_ignored():
    # Unlike find_last_not_null_*, this one ignores nullability.
    tm = _tm(("a", NUM_OID, NOT_NULL), ("b", STR_OID, NULLABLE))
    assert executor.find_last_n_str_num_column(tm, 5) == "b,a"


def test_find_last_n_str_num_more_than_available():
    tm = _tm(("a", NUM_OID, NULLABLE))
    assert executor.find_last_n_str_num_column(tm, 3) == "a"


def test_find_last_n_str_num_none_returns_empty():
    tm = _tm(("c", DATE_OID, NULLABLE))
    assert executor.find_last_n_str_num_column(tm, 3) == ""


def test_is_number_string_class_type_by_name_case_insensitive():
    tm = _tm(("Amt", NUM_OID, NULLABLE), ("Name", STR_OID, NULLABLE), ("Dt", DATE_OID, NULLABLE))
    assert executor.is_number_class_type(tm, "amt") is True
    assert executor.is_number_class_type(tm, "name") is False
    assert executor.is_string_class_type(tm, "NAME") is True
    assert executor.is_string_class_type(tm, "amt") is False
    # date column is neither
    assert executor.is_number_class_type(tm, "dt") is False
    assert executor.is_string_class_type(tm, "dt") is False


def test_is_class_type_absent_column_is_false():
    tm = _tm(("amt", NUM_OID, NULLABLE))
    assert executor.is_number_class_type(tm, "nope") is False
    assert executor.is_string_class_type(tm, "nope") is False
