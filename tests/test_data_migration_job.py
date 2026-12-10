"""Tests for DataMigrationJob (M7b).

Unit level with fakes (no live DB). The highest-value assertions are on *wiring*,
not isolated helpers:
  - the read→batch-write→batch-load loop in _run_select actually writes the right
    number of batch files and calls the loader the right number of times, on the
    right loadbatch dirs, with row totals that reconcile (read == load == server);
  - the COPY FROM SQL text is exactly what the target needs (delimiter/null/header/
    column list);
  - _clean_before_load emits the right statement per partition/truncate/delete mode;
  - the per-char escape matches the Java original (newline, \\N, \\., \\);
  - the M7c paths (offline mode, select-vsql, hdfs) fail loudly, not silently.
A live e2e (tests/live_smoke_m7b.py) proves the real V25→SynxDB copy.
"""

import os

import pytest

from vertica2synxdb.context import JobContext
from vertica2synxdb.migrate.data.data_migration_job import DataMigrationJob, _col_to_str
from vertica2synxdb.migrate.schema.meta.table_meta import ColumnMeta, TableMeta
from vertica2synxdb.sqlprocess import executor, converter
from vertica2synxdb import connection
from vertica2synxdb.utility import file_utility, file_writer_util


# --------------------------------------------------------------------------- #
# fakes                                                                        #
# --------------------------------------------------------------------------- #
class FakeCursor:
    def __init__(self, rows=None, description=None, fetchone_row=None, rowcount=0, recorder=None):
        self._rows = list(rows or [])
        self._idx = 0
        self._description = description
        self._fetchone_row = fetchone_row
        self.rowcount = rowcount
        self.executed = recorder if recorder is not None else []
        self.copied = []

    @property
    def description(self):
        return self._description

    def execute(self, sql):
        self.executed.append(sql)

    def __iter__(self):
        return iter(self._rows)

    def fetchone(self):
        # explicit override (count queries); else pop rows in sequence for streaming
        if self._fetchone_row is not None:
            return self._fetchone_row
        if self._idx < len(self._rows):
            r = self._rows[self._idx]
            self._idx += 1
            return r
        return None

    def fetchall(self):
        return list(self._rows)

    def copy_expert(self, sql, f):
        self.copied.append((sql, f.read()))

    def close(self):
        pass


class FakeConn:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor


def _ctx_online():
    ctx = JobContext()
    ctx.mode = "online"
    ctx.source_host, ctx.source_port, ctx.source_db_name = "h", "5433", "db"
    ctx.column_value_separator = "|"
    ctx.read_row_count = 10
    ctx.load_batch_count = 2
    ctx.data_migration_way = "select-together"
    ctx.extable_create_encoding = "UTF8"
    return ctx


# --------------------------------------------------------------------------- #
# _col_to_str / escape                                                         #
# --------------------------------------------------------------------------- #
def test_col_to_str():
    assert _col_to_str(None) is None
    assert _col_to_str(123) == "123"
    assert _col_to_str("x") == "x"


def test_escape_newline_backslash_markers():
    e = DataMigrationJob._escape_col_value
    assert e("a\nb") == "a\\nb"           # newline -> backslash-n
    assert e("\\N") == "\\\\N"            # \N  -> \\N
    assert e("\\.") == "\\\\."            # \.  -> \\.
    assert e("x\\y") == "x\\\\y"          # lone backslash -> \\
    assert e("end\\") == "end\\\\"        # trailing backslash
    assert e("plain") == "plain"


# --------------------------------------------------------------------------- #
# _run_select — the read/write/load batching wiring                            #
# --------------------------------------------------------------------------- #
def test_run_select_batching_wiring(monkeypatch):
    ctx = _ctx_online()
    job = DataMigrationJob()

    # 25 single-column rows
    rows = [("r%d" % i,) for i in range(25)]
    cur = FakeCursor(rows=rows, description=[("c1", 9, 0, 0, None, None, True)])
    monkeypatch.setattr(connection, "get_connection_new", lambda ctx, loc: FakeConn(cur))
    monkeypatch.setattr(connection, "close_connection_new", lambda conn: None)
    monkeypatch.setattr(file_utility, "create_dir", lambda d: None)
    monkeypatch.setattr(file_utility, "remove_dir", lambda d: None)

    # record files written per dir
    writes = {}

    def fake_write(path, lines, append):
        d = os.path.dirname(path)
        writes[d] = writes.get(d, 0) + len(lines)
    monkeypatch.setattr(file_writer_util, "write_to_file", fake_write)

    # loader returns rows present in that dir, and records the call
    load_calls = []

    def fake_load(self, ctx, include_table, col_name_list, table_data_sub_dir, table_meta,
                  count_sql, stat_column, stat_column_value, data_split_index):
        load_calls.append(table_data_sub_dir)
        return writes.get(table_data_sub_dir, 0)
    monkeypatch.setattr(DataMigrationJob, "_load_table_data", fake_load)

    final = {}

    def fake_final(self, include_table, ctx, tr, tl, ts, *a, **k):
        final.update(total_read=tr, total_load=tl, total_server=ts)
    monkeypatch.setattr(DataMigrationJob, "write_data_migration_final_result_message", fake_final)
    monkeypatch.setattr(DataMigrationJob, "_do_workaround", lambda self, ctx, t: None)

    job._run_select(
        ctx, read_row_count=10, load_batch_count=2, include_table="s.t", table_meta=None,
        stat_column=None, stat_column_value=None, stat_row_limit=None,
        data_sql="select * from s.t", count_sql="select count(*) from s.t",
        column_value_separator="|", stat_column_one_value=None, table_data_dir="/d",
        data_split_index=0, data_split_column_expr_with_value=None, table_query_total_count=25,
        do_replace_0x00=False, replace_0x00to=None, do_replace_0x01=False, replace_0x01to=None,
        total_read_rows=0, total_load_rows=0, total_load_rows_from_server_response=0, total_load_rows_size=0)

    # 25 rows / 10 per file = 3 batch files (10, 10, 5)
    assert sum(writes.values()) == 25
    # loads: one full loadbatch (loadbatch-0 = 2 files) at row 20, then remaining (loadbatch-1) at end
    assert len(load_calls) == 2
    assert load_calls[0].endswith("loadbatch-0")
    assert load_calls[1].endswith("loadbatch-1")
    # totals reconcile: read == load == server response == 25
    assert final == {"total_read": 25, "total_load": 25, "total_server": 25}


def test_run_select_null_and_separator(monkeypatch):
    ctx = _ctx_online()
    ctx.read_row_count = 100  # one batch, flush at end
    ctx.load_batch_count = 1
    job = DataMigrationJob()

    rows = [("a", None, "c")]  # middle value NULL -> "\N"
    cur = FakeCursor(rows=rows, description=[("x", 9, 0, 0, None, None, True)] * 3)
    monkeypatch.setattr(connection, "get_connection_new", lambda ctx, loc: FakeConn(cur))
    monkeypatch.setattr(connection, "close_connection_new", lambda conn: None)
    monkeypatch.setattr(file_utility, "create_dir", lambda d: None)

    captured = {}

    def fake_write(path, lines, append):
        captured["lines"] = lines
    monkeypatch.setattr(file_writer_util, "write_to_file", fake_write)
    monkeypatch.setattr(DataMigrationJob, "_load_table_data", lambda *a, **k: 1)
    monkeypatch.setattr(DataMigrationJob, "write_data_migration_final_result_message", lambda *a, **k: None)
    monkeypatch.setattr(DataMigrationJob, "_do_workaround", lambda self, ctx, t: None)

    job._run_select(
        ctx, 100, 1, "s.t", None, None, None, None, "select * from s.t",
        "select count(*) from s.t", "|", None, "/d", 0, None, 1,
        False, None, False, None, 0, 0, 0, 0)

    assert captured["lines"] == ["a|\\N|c\n"]


# --------------------------------------------------------------------------- #
# _load_with_copy_from — the COPY SQL text                                     #
# --------------------------------------------------------------------------- #
def test_copy_from_sql_and_rowcount(monkeypatch, tmp_path):
    ctx = _ctx_online()
    ctx.load_with_copy_from = True
    f1 = tmp_path / "a.csv"
    f1.write_text("1|x\n2|y\n")
    f2 = tmp_path / "b.csv"
    f2.write_text("3|z\n")

    cur = FakeCursor(rowcount=2)

    class SeqConn:
        def __init__(self):
            self.rowcounts = iter([2, 1])

        def cursor(self):
            c = FakeCursor(rowcount=next(self.rowcounts))
            SeqConn.last = c
            return c

    conn = SeqConn()
    monkeypatch.setattr(connection, "get_connection_new", lambda ctx, loc: conn)
    monkeypatch.setattr(connection, "close_connection_new", lambda conn: None)
    monkeypatch.setattr(file_utility, "list_files", lambda d: [str(f1), str(f2)])
    monkeypatch.setattr(converter, "do_table_map_conversion_one_stmt", lambda t, ctx: t)
    monkeypatch.setattr(converter, "do_schema_map_conversion_one_stmt", lambda t, ctx: t)

    seen_sql = []
    orig_cursor = SeqConn.cursor

    def spy_cursor(self):
        c = orig_cursor(self)
        _orig_exec = c.copy_expert

        def rec(sql, fobj):
            seen_sql.append(sql)
            return _orig_exec(sql, fobj)
        c.copy_expert = rec
        return c
    monkeypatch.setattr(SeqConn, "cursor", spy_cursor)

    n = job_load_copy(ctx)
    assert n == 3  # 2 + 1
    assert seen_sql, "copy_expert was called"
    sql = seen_sql[0]
    assert sql.startswith("COPY s.t (c1,c2) FROM STDIN WITH (FORMAT text")
    assert "DELIMITER '|'" in sql
    assert "NULL '\\N'" in sql
    assert "ENCODING 'UTF8'" in sql


def job_load_copy(ctx):
    job = DataMigrationJob()
    return job._load_with_copy_from(ctx, "s.t", "c1,c2", "/d", "s.t")


# --------------------------------------------------------------------------- #
# _clean_before_load_table_data — representative modes                         #
# --------------------------------------------------------------------------- #
def _patch_exec(monkeypatch):
    calls = {"execute": [], "execute_others": []}
    monkeypatch.setattr(executor, "execute", lambda ctx, loc, sql: calls["execute"].append(sql) or 0)
    monkeypatch.setattr(executor, "execute_others", lambda ctx, loc, sql: calls["execute_others"].append(sql) or True)
    monkeypatch.setattr(converter, "do_table_map_conversion_one_stmt", lambda t, ctx: t)
    monkeypatch.setattr(converter, "do_schema_map_conversion_one_stmt", lambda t, ctx: t)
    return calls


def test_clean_truncate_before_load(monkeypatch):
    calls = _patch_exec(monkeypatch)
    monkeypatch.setattr(executor, "is_partition_table", lambda ctx, t: False)
    monkeypatch.setattr(executor, "get_partition_column_name", lambda ctx, t: "")
    ctx = JobContext()
    ctx.truncate_before_load = True
    DataMigrationJob()._clean_before_load_table_data(ctx, "s.t", True, None, None)
    assert calls["execute"] == ["truncate table s.t ;"]


def test_clean_delete_nonpartitioned_with_statcolumn(monkeypatch):
    calls = _patch_exec(monkeypatch)
    monkeypatch.setattr(executor, "is_partition_table", lambda ctx, t: False)
    monkeypatch.setattr(executor, "get_partition_column_name", lambda ctx, t: "")
    ctx = JobContext()
    ctx.delete_before_load = True
    DataMigrationJob()._clean_before_load_table_data(ctx, "s.t", True, "d", "20260101")
    assert calls["execute"] == ["delete from s.t  where ( d = '20260101' ) "]


def test_clean_drop_partition(monkeypatch):
    calls = _patch_exec(monkeypatch)
    monkeypatch.setattr(executor, "is_partition_table", lambda ctx, t: True)
    monkeypatch.setattr(executor, "get_partition_column_name", lambda ctx, t: "d")
    ctx = JobContext()
    ctx.clean_partition_before_load = True
    DataMigrationJob()._clean_before_load_table_data(ctx, "s.t", True, "d", "20260101")
    assert " select drop_partition('s.t', '20260101') " in calls["execute_others"]


def test_clean_not_first_time_is_noop(monkeypatch):
    calls = _patch_exec(monkeypatch)
    monkeypatch.setattr(executor, "is_partition_table", lambda ctx, t: True)
    monkeypatch.setattr(executor, "get_partition_column_name", lambda ctx, t: "d")
    ctx = JobContext()
    ctx.truncate_before_load = True
    DataMigrationJob()._clean_before_load_table_data(ctx, "s.t", False, "d", "x")
    assert calls["execute"] == [] and calls["execute_others"] == []


# --------------------------------------------------------------------------- #
# write final result                                                          #
# --------------------------------------------------------------------------- #
def test_final_result_match_vs_mismatch():
    job = DataMigrationJob()
    job.write_data_migration_final_result_message("t", JobContext(), 10, 10, 10, None, None, None, 0, None, None)
    assert job.class_final_result is True
    job.write_data_migration_final_result_message("t", JobContext(), 10, 10, 9, None, None, None, 0, None, None)
    assert job.class_final_result is False  # mismatch flips the shared flag


# --------------------------------------------------------------------------- #
# adjust_separator                                                            #
# --------------------------------------------------------------------------- #
def test_adjust_separator_switches_when_conflicting(monkeypatch):
    ctx = _ctx_online()
    ctx.column_value_separator = "|"
    ctx.column_value_separator_auto_adjust = True
    # sample rows contain '|' -> must switch to first non-conflicting candidate
    cur = FakeCursor(rows=[("a|b", "c")], description=[("x", 9, 0, 0, None, None, True)] * 2)
    DataMigrationJob()._adjust_separator(ctx, "s.t", "|", "select * from s.t limit 10", cur)
    assert ctx.get_column_value_separator() != "|"
    assert ctx.get_column_value_separator() == "~"  # first candidate, data has no '~'


def test_adjust_separator_keeps_when_ok(monkeypatch):
    ctx = _ctx_online()
    ctx.column_value_separator = "|"
    ctx.column_value_separator_auto_adjust = True
    cur = FakeCursor(rows=[("abc", "def")], description=[("x", 9, 0, 0, None, None, True)] * 2)
    DataMigrationJob()._adjust_separator(ctx, "s.t", "|", "sql", cur)
    assert ctx.get_column_value_separator() == "|"


# --------------------------------------------------------------------------- #
# start_gpfdist                                                                #
# --------------------------------------------------------------------------- #
class FakePopen:
    def __init__(self, stdout_lines, stderr_lines=None):
        self.stdout = iter(stdout_lines)
        self.stderr = iter(stderr_lines or [])
        self.killed = False

    def kill(self):
        self.killed = True


def test_start_gpfdist_success(monkeypatch):
    import vertica2synxdb.migrate.data.data_migration_job as dmj
    monkeypatch.setattr(dmj.subprocess, "Popen",
                        lambda *a, **k: FakePopen(["Serving HTTP on port 20001\n"]))
    proc = DataMigrationJob().start_gpf_dists("/d", 20001, "/tmp/g.log", None)
    assert isinstance(proc, FakePopen)


def test_start_gpfdist_failure_raises(monkeypatch):
    import vertica2synxdb.migrate.data.data_migration_job as dmj
    monkeypatch.setattr(dmj.subprocess, "Popen",
                        lambda *a, **k: FakePopen(["some other line\n"]))
    with pytest.raises(Exception):
        DataMigrationJob().start_gpf_dists("/d", 20001, "/tmp/g.log", None)


# --------------------------------------------------------------------------- #
# M7c boundaries fail loudly                                                   #
# --------------------------------------------------------------------------- #
def test_offline_mode_not_implemented():
    ctx = JobContext()
    ctx.mode = "offline"
    ctx.include_table = "s.t"
    ctx.column_value_separator = "|"
    with pytest.raises(NotImplementedError):
        DataMigrationJob().do_it(ctx)


@pytest.mark.parametrize("way", ["select-vsql", "hdfs"])
def test_vsql_hdfs_not_implemented(monkeypatch, way):
    ctx = _ctx_online()
    ctx.data_migration_way = way
    ctx.try_get_data_anyway = None
    job = DataMigrationJob()

    cur = FakeCursor(rows=[], description=[("c", 9, 0, 0, None, None, True)], fetchone_row=(5,))
    monkeypatch.setattr(connection, "get_connection_new", lambda ctx, loc: FakeConn(cur))
    monkeypatch.setattr(connection, "close_connection_new", lambda conn: None)
    monkeypatch.setattr(file_utility, "create_dir", lambda d: None)

    with pytest.raises(NotImplementedError):
        job.migrate_one_split(
            ctx, 10, 2, "s.t", None, None, None, None, "", " where x ", " where y ",
            "|", None, "/d", "/dh", 0, None)
