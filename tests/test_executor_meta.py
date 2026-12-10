"""Tests for the M7a data-migration helpers in sqlprocess.executor.

Verifies business intent that a live DB would otherwise hide:
  - get_table_meta builds TableMeta from a DB-API cursor.description (name +
    type_code + null_ok), exactly as the source Vertica would deliver it;
  - get_escape_col_query_str wraps ONLY string columns in the backslash/newline
    replace(), emitting the exact SQL text the Java original did (the escaping is
    what keeps '\' and newlines from corrupting the delimited extract), and layers
    CHR(0)/CHR(1) replacement when configured;
  - is_partition_table / get_partition_column_name emit the right catalog query for
    SynxDB 4.x (relkind='p' / pg_partitioned_table) vs legacy GP (pg_partition), for
    both schema-qualified and bare names, and parse the result correctly.

The partition probes hit pg_* catalogs, so they use a recording fake cursor (sqlite
has no pg_namespace); the SQL text and the result parsing are what matter and are
asserted directly. A live smoke (tests/live_smoke_m7a.py) proves the queries run.
"""

import pytest

from vertica2synxdb.context import JobContext
from vertica2synxdb.sqlprocess import executor
from vertica2synxdb.migrate.schema.meta.table_meta import ColumnMeta, TableMeta
from vertica2synxdb import connection


class FakeCursor:
    def __init__(self, description=None, fetchone_row=None, recorder=None):
        self._description = description
        self._fetchone_row = fetchone_row
        self.executed = recorder if recorder is not None else []

    @property
    def description(self):
        return self._description

    def execute(self, sql):
        self.executed.append(sql)

    def fetchone(self):
        return self._fetchone_row

    def close(self):
        pass


class FakeConn:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor


# --------------------------------------------------------------------------- #
# get_table_meta                                                              #
# --------------------------------------------------------------------------- #
def test_get_table_meta_builds_from_description():
    # shape mirrors vertica_python's 7-tuple: (name, type_code, ..., null_ok)
    desc = [
        ("id", 6, 20, 8, None, None, False),
        ("descr", 9, 200, -1, None, None, True),
        ("note", 115, 60000, -1, None, None, True),
    ]
    cur = FakeCursor(description=desc)
    tm = executor.get_table_meta(FakeConn(cur), "v2s_m6.rep_sales")

    assert cur.executed == ["select * from v2s_m6.rep_sales where 1=2; "]
    assert tm.get_schema_table_name() == "v2s_m6.rep_sales"
    assert tm.get_col_names() == "id,descr,note"
    assert tm.get_col_meta("descr").is_string_class_type() is True
    assert tm.get_col_meta("id").is_number_class_type() is True
    assert tm.get_col_meta("id").is_not_nullable() is True
    assert tm.get_col_meta("descr").is_not_nullable() is False


# --------------------------------------------------------------------------- #
# get_escape_col_query_str                                                     #
# --------------------------------------------------------------------------- #
def _meta_string_and_number():
    tm = TableMeta("v2s_m6.t")
    tm.add_col_meta(ColumnMeta("descr", 9, None, True))   # string -> wrapped
    tm.add_col_meta(ColumnMeta("id", 6, None, False))     # number -> bare
    return tm


def test_escape_wraps_only_string_columns():
    ctx = JobContext()  # do_replace_0x00/01 default False
    out = executor.get_escape_col_query_str(ctx, _meta_string_and_number())
    expected = (
        "replace(replace(descr, '\\', '\\\\\\\\'), E'\\n', E'\\\\\\\\n'), id"
    )
    assert out == expected


def test_escape_layers_chr0_and_chr1_when_enabled():
    ctx = JobContext()
    ctx.do_replace_0x00 = True
    ctx.replace_0x00to = "?"
    ctx.do_replace_0x01 = True
    ctx.replace_0x01to = "#"
    tm = TableMeta("v2s_m6.t")
    tm.add_col_meta(ColumnMeta("descr", 9, None, True))
    out = executor.get_escape_col_query_str(ctx, tm)
    inner = "replace(replace(descr, '\\', '\\\\\\\\'), E'\\n', E'\\\\\\\\n')"
    expected = "replace(replace(%s, CHR(0), '?'), CHR(1), '#')" % inner
    assert out == expected


def test_escape_number_only_is_bare():
    ctx = JobContext()
    tm = TableMeta("v2s_m6.t")
    tm.add_col_meta(ColumnMeta("id", 6, None, False))
    tm.add_col_meta(ColumnMeta("qty", 6, None, True))
    assert executor.get_escape_col_query_str(ctx, tm) == "id, qty"


# --------------------------------------------------------------------------- #
# is_partition_table / get_partition_column_name                              #
#                                                                             #
# The native-vs-legacy catalog choice is made by probing pg_partition, not by #
# ctx.is_v4x() (see executor._target_uses_legacy_partition_catalog). Here we   #
# monkeypatch that probe to assert the right query goes out for each target    #
# shape; the probe's own logic is tested separately, and a live smoke confirms #
# the real target (SynxDB 4.5 -> native).                                      #
# --------------------------------------------------------------------------- #
@pytest.fixture
def probe(monkeypatch):
    rec = []

    def _install(fetchone_row, legacy):
        cur = FakeCursor(fetchone_row=fetchone_row, recorder=rec)
        monkeypatch.setattr(connection, "get_connection", lambda ctx, loc: FakeConn(cur))
        monkeypatch.setattr(executor, "_target_uses_legacy_partition_catalog",
                            lambda ctx: legacy)
        return rec

    return _install


def test_target_uses_legacy_partition_catalog_probe(monkeypatch):
    # directly exercise the probe: it must query pg_partition and parse the count
    rec = []
    for present, expected in [((1,), True), ((0,), False), (None, False)]:
        rec.clear()
        cur = FakeCursor(fetchone_row=present, recorder=rec)
        monkeypatch.setattr(connection, "get_connection", lambda ctx, loc: FakeConn(cur))
        assert executor._target_uses_legacy_partition_catalog(JobContext()) is expected
        assert "pg_class where relname='pg_partition'" in rec[0]


def test_is_partition_table_native_schema_qualified(probe):
    rec = probe((1,), legacy=False)
    assert executor.is_partition_table(JobContext(), "v2s_m6.rep_sales") is True
    sql = rec[0]
    assert "c.relkind='p'" in sql
    assert "n.nspname='v2s_m6'" in sql
    assert "c.relname='rep_sales'" in sql
    assert "pg_partition" not in sql  # native path must not use the legacy catalog


def test_is_partition_table_native_zero_is_false(probe):
    rec = probe((0,), legacy=False)
    assert executor.is_partition_table(JobContext(), "rep_sales") is False
    assert "current_schema()" in rec[0]


def test_is_partition_table_legacy_gp(probe):
    rec = probe((1,), legacy=True)
    assert executor.is_partition_table(JobContext(), "s.t") is True
    sql = rec[0]
    assert "pg_partition p" in sql
    assert "p.parrelid = c.oid" in sql
    assert "relkind='p'" not in sql


def test_get_partition_column_name_native(probe):
    rec = probe(("statis_month",), legacy=False)
    assert executor.get_partition_column_name(JobContext(), "v2s_m6.rep_sales") == "statis_month"
    sql = rec[0]
    assert "pg_partitioned_table" in sql
    assert "p.partattrs[0]" in sql


def test_get_partition_column_name_legacy_and_empty(probe):
    rec = probe(None, legacy=True)  # no row -> ""
    assert executor.get_partition_column_name(JobContext(), "t") == ""
    sql = rec[0]
    assert "pg_partition p" in sql
    assert "p.paratts[0]" in sql
    assert "current_schema()" in sql


def test_invalid_table_name_raises(probe):
    probe((1,), legacy=False)
    with pytest.raises(ValueError):
        executor.is_partition_table(JobContext(), "a.b.c")
