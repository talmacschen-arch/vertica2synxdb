"""Tests for DataComparisonJob (M8).

Unit level with fakes (no live DB). The high-value assertions are on *wiring*:
  - --compare-type dispatch (count / specificColumn / lastNotNull / lastN / invalid),
    and that the final result ANDs every per-table/per-value comparison;
  - the aggregate SQL text built for each side is exactly what the mode implies
    (count(*), sum/avg over number vs length() over string, extra count(*) prefix);
  - stat-column WHERE + partition child-table name selection;
  - data-where-extra-expr merging;
  - PASS/FAIL driven by data_utility.compare_value (numeric-aware, scale-tolerant);
  - a per-table error is caught -> FAIL and does not abort the run.

A live e2e (tests/live_smoke_m8.py) proves a real V25 vs SynxDB comparison.
"""

import pytest

from vertica2synxdb.context import JobContext
from vertica2synxdb.migrate.compare.data_comparison_job import DataComparisonJob
from vertica2synxdb.migrate.schema.meta.table_meta import ColumnMeta, TableMeta
from vertica2synxdb.sqlprocess import executor
from vertica2synxdb import connection


STR_OID, NUM_OID, DATE_OID = 9, 6, 10


class RecCursor:
    """Records executed SQL; returns preset rows from successive fetchone()."""

    def __init__(self, fetch_rows, executed):
        self._fetch = list(fetch_rows)
        self._i = 0
        self.executed = executed

    def execute(self, sql):
        self.executed.append(sql)

    def fetchone(self):
        if self._i < len(self._fetch):
            r = self._fetch[self._i]
            self._i += 1
            return r
        return None

    def close(self):
        pass


class RecConn:
    def __init__(self, cursor):
        self._c = cursor

    def cursor(self):
        return self._c


def _tm(*cols):
    tm = TableMeta("myt")
    for name, oid, null_ok in cols:
        tm.add_col_meta(ColumnMeta(name, oid, None, null_ok))
    return tm


def _ctx():
    ctx = JobContext()
    ctx.include_table = "myt"
    ctx.compare_scale = "0"
    ctx.data_where_extra_expr_list = None
    return ctx


def _wire(monkeypatch, src_rows, dst_rows, table_meta=None,
          is_part=False, part_col=""):
    """Patch DB touchpoints; return (src_exec, dst_exec) SQL recorders."""
    src_exec, dst_exec = [], []
    src_conn = RecConn(RecCursor(src_rows, src_exec))
    dst_conn = RecConn(RecCursor(dst_rows, dst_exec))

    def fake_get_new(ctx, loc):
        return src_conn if loc == "src" else dst_conn

    monkeypatch.setattr(connection, "get_connection_new", fake_get_new)
    monkeypatch.setattr(connection, "close_connection_new", lambda c: None)
    monkeypatch.setattr(executor, "get_table_meta",
                        lambda conn, t: table_meta if table_meta is not None else _tm(("id", NUM_OID, False)))
    monkeypatch.setattr(executor, "is_partition_table", lambda ctx, t: is_part)
    monkeypatch.setattr(executor, "get_partition_column_name", lambda ctx, t: part_col)
    return src_exec, dst_exec


# --------------------------------------------------------------------------- #
# dispatch                                                                     #
# --------------------------------------------------------------------------- #
def test_count_pass(monkeypatch):
    ctx = _ctx()
    ctx.compare_type = "count"
    src_exec, dst_exec = _wire(monkeypatch, [(100,)], [(100,)])
    assert DataComparisonJob().do_it(ctx) is True
    assert "count(*)" in src_exec[0]
    assert "from myt" in src_exec[0]
    assert "count(*)" in dst_exec[0]


def test_count_fail_when_values_differ(monkeypatch):
    ctx = _ctx()
    ctx.compare_type = "count"
    _wire(monkeypatch, [(100,)], [(99,)])
    assert DataComparisonJob().do_it(ctx) is False


def test_invalid_compare_type_is_false(monkeypatch):
    ctx = _ctx()
    ctx.compare_type = "bogus"
    # no DB should be touched; wire anyway so nothing real is called
    _wire(monkeypatch, [], [])
    assert DataComparisonJob().do_it(ctx) is False


def test_multiple_types_anded(monkeypatch):
    # count PASS but specificColumn FAIL -> overall FAIL
    ctx = _ctx()
    ctx.compare_type = "count,specificColumn"
    ctx.compare_column = "id"
    ctx.compare_algorithm = "count"
    # count: src/dst 5/5 PASS ; specificColumn: src/dst 5/6 FAIL
    _wire(monkeypatch, [(5,), (5,)], [(5,), (6,)],
          table_meta=_tm(("id", NUM_OID, False)))
    assert DataComparisonJob().do_it(ctx) is False


# --------------------------------------------------------------------------- #
# aggregate SQL text                                                           #
# --------------------------------------------------------------------------- #
def test_specific_sum_number_column(monkeypatch):
    ctx = _ctx()
    ctx.compare_type = "specificColumn"
    ctx.compare_column = "amt"
    ctx.compare_algorithm = "sum"
    src_exec, _ = _wire(monkeypatch, [(123,)], [(123,)],
                        table_meta=_tm(("amt", NUM_OID, False)))
    assert DataComparisonJob().do_it(ctx) is True
    assert "sum(amt)" in src_exec[0]


def test_specific_sum_string_column_uses_length(monkeypatch):
    ctx = _ctx()
    ctx.compare_type = "specificColumn"
    ctx.compare_column = "name"
    ctx.compare_algorithm = "sum"
    src_exec, _ = _wire(monkeypatch, [(50,)], [(50,)],
                        table_meta=_tm(("name", STR_OID, False)))
    assert DataComparisonJob().do_it(ctx) is True
    assert "sum(length(name))" in src_exec[0]


def test_do_total_row_count_prepends_count_star(monkeypatch):
    ctx = _ctx()
    ctx.compare_type = "specificColumn"
    ctx.compare_column = "id"
    ctx.compare_algorithm = "count"
    ctx.do_total_row_count_if_count_one_column = True
    # now two result columns: count(*), count(id)
    src_exec, dst_exec = _wire(monkeypatch, [(10, 10)], [(10, 10)],
                               table_meta=_tm(("id", NUM_OID, False)))
    assert DataComparisonJob().do_it(ctx) is True
    assert "count(*)," in src_exec[0]
    assert "count(id)" in src_exec[0]


def test_sum_on_non_computable_column_fails_and_continues(monkeypatch):
    # date column: not number, not string -> "not computable" -> caught -> FAIL
    ctx = _ctx()
    ctx.compare_type = "specificColumn"
    ctx.compare_column = "dt"
    ctx.compare_algorithm = "sum"
    _wire(monkeypatch, [(1,)], [(1,)], table_meta=_tm(("dt", DATE_OID, False)))
    assert DataComparisonJob().do_it(ctx) is False


# --------------------------------------------------------------------------- #
# stat column + partition child table                                         #
# --------------------------------------------------------------------------- #
def test_stat_column_where_and_child_partition_table(monkeypatch):
    ctx = _ctx()
    ctx.compare_type = "specificColumn"
    ctx.compare_column = "id"
    ctx.compare_algorithm = "count"
    ctx.stat_column = "statis_date"
    ctx.stat_column_value = "20260101"
    ctx.behavior_option_use_child_part_table_name = True
    src_exec, dst_exec = _wire(
        monkeypatch, [(7,)], [(7,)],
        table_meta=_tm(("statis_date", DATE_OID, False), ("id", NUM_OID, False)),
        is_part=True, part_col="statis_date")
    assert DataComparisonJob().do_it(ctx) is True
    # source has the stat-column where clause
    assert "statis_date = '20260101'" in src_exec[0]
    # dest reads from the child partition table
    assert "myt_1_prt_p_20260101" in dst_exec[0]


def test_stat_date_to_month_partition(monkeypatch):
    # stat_column statis_date but partition column statis_month -> month derived
    ctx = _ctx()
    ctx.compare_type = "specificColumn"
    ctx.compare_column = "id"
    ctx.compare_algorithm = "count"
    ctx.stat_column = "statis_date"
    ctx.stat_column_value = "20260101"
    ctx.behavior_option_use_child_part_table_name = True
    _src, dst_exec = _wire(
        monkeypatch, [(7,)], [(7,)],
        table_meta=_tm(("statis_date", DATE_OID, False), ("id", NUM_OID, False)),
        is_part=True, part_col="statis_month")
    assert DataComparisonJob().do_it(ctx) is True
    assert "statis_month = '202601'" in dst_exec[0]
    assert "myt_1_prt_p_202601" in dst_exec[0]


# --------------------------------------------------------------------------- #
# extra where exprs                                                            #
# --------------------------------------------------------------------------- #
def test_data_where_extra_expr_merged(monkeypatch):
    ctx = _ctx()
    ctx.compare_type = "count"
    ctx.data_where_extra_expr_list = ["a>1", "b<2"]
    src_exec, _ = _wire(monkeypatch, [(3,)], [(3,)])
    assert DataComparisonJob().do_it(ctx) is True
    sql = src_exec[0]
    assert "a>1" in sql and "b<2" in sql and " and " in sql


# --------------------------------------------------------------------------- #
# auto-pick compare columns                                                    #
# --------------------------------------------------------------------------- #
def test_last_not_null_mode_picks_column(monkeypatch):
    ctx = _ctx()
    ctx.compare_type = "lastNotNullStrNumColumn"
    ctx.compare_algorithm = "count"
    # qualifying not-null str/num: id (first) -> count(id)
    src_exec, _ = _wire(
        monkeypatch, [(4,)], [(4,)],
        table_meta=_tm(("id", NUM_OID, False), ("note", STR_OID, True)))
    assert DataComparisonJob().do_it(ctx) is True
    assert "count(id)" in src_exec[0]


def test_last_n_mode_uses_compare_last_n(monkeypatch):
    ctx = _ctx()
    ctx.compare_type = "lastNStrNumColumn"
    ctx.compare_algorithm = "count"
    ctx.compare_last_n = "2"
    # str/num in order a,b -> reverse keep 2 -> "b,a" -> two result columns
    src_exec, _ = _wire(
        monkeypatch, [(1, 1)], [(1, 1)],
        table_meta=_tm(("a", NUM_OID, True), ("b", STR_OID, True)))
    assert DataComparisonJob().do_it(ctx) is True
    assert "count(b)" in src_exec[0] and "count(a)" in src_exec[0]


def test_stat_column_missing_in_table_fails(monkeypatch):
    ctx = _ctx()
    ctx.compare_type = "specificColumn"
    ctx.compare_column = "id"
    ctx.compare_algorithm = "count"
    ctx.stat_column = "statis_month"      # not in the table
    ctx.stat_column_value = "202601"
    _wire(monkeypatch, [(1,)], [(1,)], table_meta=_tm(("id", NUM_OID, False)))
    assert DataComparisonJob().do_it(ctx) is False


# --------------------------------------------------------------------------- #
# empty-table NULL aggregate — faithful to Java String + null = "null"         #
# (regression for the M11 live-e2e port bug: an empty table's                  #
#  sum(length(col)) is SQL NULL; the old `str + None` crashed and wrongly      #
#  FAILed, where Java joins "null" and the two equal sides PASS)               #
# --------------------------------------------------------------------------- #
def test_read_compare_row_value_null_becomes_literal_null():
    from vertica2synxdb.migrate.compare.data_comparison_job import _read_compare_row_value
    # count=0 (non-null), sum(length)=NULL, trailing value present
    cur = RecCursor([(0, None, 5)], [])
    assert _read_compare_row_value(cur, 3) == "0,null,5"


def test_read_compare_row_value_leading_null():
    from vertica2synxdb.migrate.compare.data_comparison_job import _read_compare_row_value
    # a leading NULL must not crash either (first value joined as "null")
    cur = RecCursor([(None, 1)], [])
    assert _read_compare_row_value(cur, 2) == "null,1"


def test_read_compare_row_value_no_row_is_empty():
    from vertica2synxdb.migrate.compare.data_comparison_job import _read_compare_row_value
    cur = RecCursor([], [])
    assert _read_compare_row_value(cur, 3) == ""


def test_empty_table_sum_string_null_compares_equal(monkeypatch):
    """End-to-end: empty table, sum(length(str)) is NULL on both sides. With the
    count(*) prefix the aggregate row is (0, None); faithful to Java both sides
    join to "0,null" and compare EQUAL -> PASS. This is the live-e2e empty_table
    path and must NOT crash on `str + None`."""
    ctx = _ctx()
    ctx.compare_type = "specificColumn"
    ctx.compare_column = "name"
    ctx.compare_algorithm = "sum"
    ctx.do_total_row_count_if_count_one_column = True      # prepend count(*)
    src_exec, _ = _wire(monkeypatch, [(0, None)], [(0, None)],
                        table_meta=_tm(("name", STR_OID, True)))
    assert DataComparisonJob().do_it(ctx) is True
    assert "sum(length(name))" in src_exec[0]


def test_empty_vs_nonempty_null_aggregate_fails_not_crashes(monkeypatch):
    """Guard the other half: NULL on one side, a real value on the other -> the
    joined strings differ -> FAIL (not a crash, not a silent pass)."""
    ctx = _ctx()
    ctx.compare_type = "specificColumn"
    ctx.compare_column = "name"
    ctx.compare_algorithm = "sum"
    ctx.do_total_row_count_if_count_one_column = True
    _wire(monkeypatch, [(0, None)], [(1, 5)],
          table_meta=_tm(("name", STR_OID, True)))
    assert DataComparisonJob().do_it(ctx) is False
