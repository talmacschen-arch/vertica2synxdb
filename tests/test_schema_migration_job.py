"""Tests for SchemaMigrationJob (M6b orchestration).

Two paths, both without a real database:
  - OFFLINE: pre-existing .sql files in the input folder are converted into the
    output folder (the convert pipeline + file round-trip); nothing is executed.
  - ONLINE (wiring): a fake source connection returns EXPORT_OBJECTS text and a
    fake dest connection RECORDS the SQL it is handed. This proves the
    extract -> convert -> execute wiring and that the converted DDL actually
    reaches the target executor. Whether SynxDB accepts that DDL is verified
    separately by the live smoke (tests/live_smoke_m6b.py), not here.

Business intent checked: the converted artifact carries the M6a semantics
(namespace stripped, deterministic DISTRIBUTED BY) all the way through the job,
and in online mode that exact DDL is what gets executed on the target.
"""

import os

import pytest

from vertica2synxdb.context import JobContext
from vertica2synxdb import connection
from vertica2synxdb.migrate.schema.schema_migration_job import SchemaMigrationJob

_FIXTURE = os.path.join(
    os.path.dirname(__file__), "fixtures", "vertica_export", "rep_schema_v25.sql")


def _fixture_text():
    with open(_FIXTURE, "r") as f:
        return f.read()


def _export_text():
    """The fixture as real EXPORT_OBJECTS would return it: DDL only, no '--'
    documentation banner (EXPORT_OBJECTS output carries no comment lines)."""
    return "\n".join(
        ln for ln in _fixture_text().splitlines() if not ln.lstrip().startswith("--"))


def _job_ctx(tmp_path, mode):
    """A ctx whose model folders resolve under tmp_path/s/{in,out}."""
    ctx = JobContext()
    ctx.folder_root = str(tmp_path)
    ctx.folder_subdir = "s"
    ctx.input_folder_model = "in"
    ctx.output_folder_model = "out"
    ctx.mode = mode
    os.makedirs(ctx.get_input_folder_model(), exist_ok=True)
    os.makedirs(ctx.get_output_folder_model(), exist_ok=True)
    return ctx


# --- fake DB-API connections ---------------------------------------------------

class _FetchCursor:
    """Source cursor: every executeQuery returns a single (text,) row."""
    def __init__(self, text):
        self._text = text
    def execute(self, sql):
        self._sql = sql
    def fetchone(self):
        return (self._text,)
    def close(self):
        pass


class _RecordCursor:
    """Dest cursor: records executed SQL; behaves like DDL (no result set)."""
    def __init__(self, sink):
        self._sink = sink
        self.rowcount = -1
        self.description = None
    def execute(self, sql):
        self._sink.append(sql)
    def close(self):
        pass


class _Conn:
    def __init__(self, cursor_factory):
        self._cursor_factory = cursor_factory
    def cursor(self):
        return self._cursor_factory()


# --- offline ------------------------------------------------------------------

def test_offline_converts_files_without_executing(tmp_path, monkeypatch):
    # no connection should ever be opened in offline mode
    def _boom(ctx, loc):
        raise AssertionError("offline mode must not open a connection")
    monkeypatch.setattr(connection, "get_connection", _boom)

    ctx = _job_ctx(tmp_path, mode="offline")
    in_path = os.path.join(ctx.get_input_folder_model(), "rep.sql")
    with open(in_path, "w") as f:
        f.write(_fixture_text())

    assert SchemaMigrationJob().do_it(ctx) is True

    out_path = os.path.join(ctx.get_output_folder_model(), "rep.sql")
    assert os.path.exists(out_path)
    with open(out_path) as f:
        out = f.read()
    # M6a semantics survived the job's convert + round trip. (The fixture's
    # documentation header comment keeps the word "default_namespace" with a
    # <schema> placeholder; what must be gone is the namespace-qualified OBJECT
    # name, which only ever appears as "default_namespace.v2s_m6".)
    assert "default_namespace.v2s_m6" not in out
    assert "DISTRIBUTED BY (id,statis_month,amount,qty,price,is_active,code,biz_date)" in out
    assert "DISTRIBUTED BY (k)" in out
    assert "CREATE PROJECTION" not in out


def test_missing_model_folder_returns_false(tmp_path):
    ctx = JobContext()
    ctx.folder_root = str(tmp_path)
    ctx.folder_subdir = "s"
    ctx.input_folder_model = None  # not configured
    ctx.output_folder_model = "out"
    ctx.mode = "offline"
    assert SchemaMigrationJob().do_it(ctx) is False


# --- online (wiring) ----------------------------------------------------------

def test_online_extract_convert_execute_wiring(tmp_path, monkeypatch):
    executed = []  # SQL handed to the dest

    src_conn = _Conn(lambda: _FetchCursor(_export_text()))
    dst_conn = _Conn(lambda: _RecordCursor(executed))

    def _get_conn(ctx, loc):
        return src_conn if loc == "src" else dst_conn
    monkeypatch.setattr(connection, "get_connection", _get_conn)

    ctx = _job_ctx(tmp_path, mode="online")
    ctx.include_table = "rep_sales"
    ctx.dest_host = "fake-target"  # non-empty -> execute phase runs

    assert SchemaMigrationJob().do_it(ctx) is True

    # phase 1: raw EXPORT_OBJECTS text was written to the input model folder
    in_path = os.path.join(ctx.get_input_folder_model(), "rep_sales.sql")
    assert os.path.exists(in_path)

    # phase 2: a converted artifact was produced
    out_path = os.path.join(ctx.get_output_folder_model(), "rep_sales.sql")
    assert os.path.exists(out_path)

    # phase 3: the converted DDL reached the target executor (wiring), carrying
    # the deterministic distribution key, with projections/KSafe dropped
    joined = "\n".join(executed)
    assert "default_namespace.v2s_m6" not in joined
    assert any("DISTRIBUTED BY (id,statis_month,amount,qty,price,is_active,code,biz_date)" in s
               for s in executed)
    assert all("CREATE PROJECTION" not in s for s in executed)
    assert all("MARK_DESIGN_KSAFE" not in s for s in executed)


def test_online_without_dest_host_skips_execution(tmp_path, monkeypatch):
    executed = []
    src_conn = _Conn(lambda: _FetchCursor(_export_text()))
    dst_conn = _Conn(lambda: _RecordCursor(executed))
    monkeypatch.setattr(connection, "get_connection",
                        lambda ctx, loc: src_conn if loc == "src" else dst_conn)

    ctx = _job_ctx(tmp_path, mode="online")
    ctx.include_table = "rep_sales"
    ctx.dest_host = None  # no target -> extract + convert only, no execute

    assert SchemaMigrationJob().do_it(ctx) is True
    assert executed == []  # nothing executed on the target
    assert os.path.exists(os.path.join(ctx.get_output_folder_model(), "rep_sales.sql"))
