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
import random
import socket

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


class DecodingCursor(FakeCursor):
    """Decodes raw bytes on fetch the way vertica_python does: strict by default."""
    unicode_error = "strict"

    def fetchall(self):
        return [tuple(v.decode("utf-8", self.unicode_error) for v in row) for row in self._rows]


@pytest.mark.parametrize("raw, expected", [
    (b"a\xffb", "|"),       # no conflict: the separator stays
    (b"a\xff|b", "~"),      # a separator next to the bad byte is still seen
    (b"a\xe4|b", "~"),      # also after a truncated multi-byte character
])
def test_adjust_separator_sample_with_invalid_utf8(raw, expected):
    ctx = _ctx_online()
    ctx.column_value_separator = "|"
    ctx.column_value_separator_auto_adjust = True
    cur = DecodingCursor(rows=[(raw, b"c")], description=[("x", 9, 0, 0, None, None, True)] * 2)
    DataMigrationJob()._adjust_separator(ctx, "s.t", "|", "sql", cur)
    assert ctx.get_column_value_separator() == expected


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


def _table_meta_c1c2():
    tm = TableMeta("s.t")
    tm.add_col_meta(ColumnMeta("c1", 9, "varchar", True))
    tm.add_col_meta(ColumnMeta("c2", 9, "varchar", True))
    return tm


# --------------------------------------------------------------------------- #
# offline mode (M7c): load pre-exported local files, no source read            #
# --------------------------------------------------------------------------- #
def test_offline_mode_loads_local_files(monkeypatch):
    ctx = JobContext()
    ctx.mode = "offline"
    ctx.include_table = "s.t"
    ctx.column_value_separator = "|"
    ctx.folder_root = "/root"
    ctx.folder_subdir = "sub"
    ctx.input_folder_data = "input-data"

    monkeypatch.setattr(file_utility, "count_dir_file_total_lines", lambda d: 42)
    clean_called = {}
    monkeypatch.setattr(DataMigrationJob, "_clean_before_load_table_data",
                        lambda self, ctx, t, first, sc, scv: clean_called.update(table=t, first=first))
    load_called = {}

    def fake_load(self, ctx, include_table, col_name_list, table_data_dir, *a, **k):
        load_called.update(table=include_table, dir=table_data_dir, cols=col_name_list)
        return 42
    monkeypatch.setattr(DataMigrationJob, "_load_table_data", fake_load)

    job = DataMigrationJob()
    result = job.do_it(ctx)

    assert result is True
    assert clean_called == {"table": "s.t", "first": True}
    assert load_called["table"] == "s.t" and load_called["cols"] is None
    assert load_called["dir"].endswith("s.t")           # input-data/.../s.t
    assert job.class_final_result is True                # 42 read == 42 load == 42 server


def test_offline_mode_rejects_multiple_tables():
    ctx = JobContext()
    ctx.mode = "offline"
    ctx.include_table = "s.t1,s.t2"
    ctx.column_value_separator = "|"
    with pytest.raises(ValueError):
        DataMigrationJob().do_it(ctx)


# --------------------------------------------------------------------------- #
# select-vsql read path (M7c): vsql subprocess builds the right command        #
# --------------------------------------------------------------------------- #
def test_vsql_path_builds_command_and_loads(monkeypatch, tmp_path):
    ctx = _ctx_online()
    ctx.data_migration_way = "select-vsql"
    ctx.source_host = "srchost"
    ctx.source_port = "5433"
    ctx.source_user = "dba"
    ctx.source_pwd = "secret"
    ctx.folder_root = str(tmp_path)
    ctx.folder_subdir = "s"
    ctx.log_folder = "log"
    os.makedirs(ctx.get_log_folder(), exist_ok=True)
    ctx.do_datadir_cleanup = False

    monkeypatch.setattr(executor, "get_escape_col_query_str", lambda ctx, tm: "ESC")
    monkeypatch.setattr(file_utility, "remove_file", lambda p: None)  # keep script to inspect

    import vertica2synxdb.migrate.data.data_migration_job as dmj
    monkeypatch.setattr(dmj.subprocess, "Popen",
                        lambda *a, **k: FakePopen(["vsql ran\n"]))
    load_called = {}
    monkeypatch.setattr(DataMigrationJob, "_load_table_data",
                        lambda self, ctx, t, cols, d, *a, **k: load_called.update(dir=d, cols=cols) or 7)
    final = {}
    monkeypatch.setattr(DataMigrationJob, "write_data_migration_final_result_message",
                        lambda self, t, ctx, tr, tl, ts, *a, **k: final.update(read=tr, load=tl, server=ts))

    sub_dir = str(tmp_path / "split")
    os.makedirs(sub_dir, exist_ok=True)
    DataMigrationJob()._run_vsql(
        ctx, "s.t", _table_meta_c1c2(), None, None, None, "select * from s.t",
        "select count(*) from s.t", None, sub_dir, 0, None, 7)

    # the generated vsql script was written under the log folder; read it back
    scripts = [p for p in os.listdir(ctx.get_log_folder()) if p.endswith(".sh")]
    assert scripts, "vsql script written"
    content = open(os.path.join(ctx.get_log_folder(), scripts[0])).read()
    assert "vsql" in content
    assert "-h srchost" in content and "-p 5433" in content and "-U dba" in content
    assert "-F '|'" in content                       # separator option (non-x01)
    assert "select ESC from s.t" in content          # escape injected via SQL
    assert ("-o '%s" % sub_dir) in content           # one output file in sub_dir
    assert load_called["dir"] == sub_dir and load_called["cols"] == "c1,c2"
    assert final == {"read": 7, "load": 7, "server": 7}


def test_vsql_path_fails_loudly_when_no_output(monkeypatch, tmp_path):
    ctx = _ctx_online()
    ctx.data_migration_way = "select-vsql"
    ctx.source_pwd = "p"
    ctx.folder_root = str(tmp_path); ctx.folder_subdir = "s"; ctx.log_folder = "log"
    os.makedirs(ctx.get_log_folder(), exist_ok=True)
    monkeypatch.setattr(executor, "get_escape_col_query_str", lambda ctx, tm: "ESC")
    monkeypatch.setattr(file_utility, "remove_file", lambda p: None)
    import vertica2synxdb.migrate.data.data_migration_job as dmj
    # no stdout, stderr without "license" -> started stays False -> raise
    monkeypatch.setattr(dmj.subprocess, "Popen",
                        lambda *a, **k: FakePopen([], ["connection refused\n"]))
    with pytest.raises(Exception):
        DataMigrationJob()._run_vsql(
            ctx, "s.t", _table_meta_c1c2(), None, None, None, "select * from s.t",
            "cnt", None, str(tmp_path), 0, None, 1)


# --------------------------------------------------------------------------- #
# hdfs read path (M7c, port-only): EXPORT TO PARQUET + gphdfs load             #
# --------------------------------------------------------------------------- #
def test_hdfs_path_export_and_load(monkeypatch):
    ctx = _ctx_online()
    ctx.data_migration_way = "hdfs"
    ctx.hdfs_folder_root_cluster_name = None          # -> hdfs://<dir> (no cluster prefix)
    ctx.hdfs_host = "nn"; ctx.hdfs_port = "50070"
    ctx.hdfs_tabledata_clean_user = "dba"; ctx.hdfs_tabledata_clean_action = "none"

    exec_sqls = []
    # the export uses execute_export_rows (reads "Rows Exported" from the result set,
    # since EXPORT TO PARQUET returns a result set, not an update count)
    monkeypatch.setattr(executor, "execute_export_rows",
                        lambda ctx, loc, sql: exec_sqls.append((loc, sql)) or 5)
    load_called = {}
    monkeypatch.setattr(DataMigrationJob, "_load_table_data",
                        lambda self, ctx, t, cols, d, *a, **k: load_called.update(dir=d) or 5)
    del_called = {}
    monkeypatch.setattr(file_utility, "generate_hdfs_data_delete_cmd",
                        lambda *a: del_called.update(args=a))
    final = {}
    monkeypatch.setattr(DataMigrationJob, "write_data_migration_final_result_message",
                        lambda self, t, ctx, tr, tl, ts, *a, **k: final.update(read=tr, load=tl, server=ts))

    DataMigrationJob()._run_hdfs(
        ctx, "s.t", _table_meta_c1c2(), None, None, None, "select * from s.t",
        "cnt", "/dh/split-0", 0, None, 5)

    assert exec_sqls == [("src", "EXPORT TO PARQUET(directory='hdfs:///dh/split-0') AS select * from s.t")]
    assert load_called["dir"] == "/dh/split-0"
    assert del_called["args"][2] == "/dh/split-0"      # hdfs_dir passed to delete cmd
    assert final == {"read": 5, "load": 5, "server": 5}


def test_load_with_gpfdist_hdfs_builds_datalake_fdw_foreign_table(monkeypatch):
    # The hdfs way reads the exported parquet via a datalake_fdw FOREIGN table over the
    # shared server (created once in do_it), NOT a gphdfs/gpfdist EXTERNAL table.
    ctx = _ctx_online()
    ctx.data_migration_way = "hdfs"
    ctx.check_rowcount_after_insert = False
    monkeypatch.setenv("VT2HD_CONTAINER_HOST_IP", "1.2.3.4")  # avoid hostname lookup

    exec_sqls = []
    monkeypatch.setattr(executor, "execute_new",
                        lambda ctx, loc, sql: exec_sqls.append(sql) or 1)

    n = DataMigrationJob()._load_with_gpfdist(
        ctx, "s.t", None, "/tmp/datadir", _table_meta_c1c2(), "select count(*) from s.t",
        "sv", 0, "s.t", "|")

    assert n == 1
    create = [s for s in exec_sqls if "create foreign table" in s][0]
    assert "create foreign table s.t_ext_sv_0 (like s.t) server v2s_hdfs_server" in create
    assert "filePath '/tmp/datadir/'" in create     # leading + trailing slash
    assert "format 'parquet'" in create
    assert "compression 'snappy'" in create          # matches Vertica EXPORT default
    assert "enableCache 'false'" in create
    assert "gphdfs" not in create                    # old gphdfs path removed
    assert "gpfdist://" not in create                # not the csv path
    # the hdfs way drops a FOREIGN table, not an EXTERNAL table
    assert any("drop foreign table if exists s.t_ext_sv_0" in s for s in exec_sqls)
    assert not any("drop external table if exists s.t_ext_sv_0" in s for s in exec_sqls)


@pytest.mark.parametrize("ext_path, url", [
    ("shared", "gpfdist://gp1:8081/shared//s.t/None-None/split-0/*"),   # gpfdist serves /srv
    (None, "gpfdist://gp1:8081///s.t/None-None/split-0/*"),             # it serves /srv/shared
])
def test_load_with_separate_gpfdist(monkeypatch, ext_path, url):
    # A gpfdist that is already running is used: its address, a path relative to its
    # data directory, and no gpfdist of our own.
    ctx = _ctx_online()
    ctx.use_separate_gpfdist = True
    ctx.separate_gpfdist_data_dir = "/srv/shared"
    ctx.separate_gpfdist_host, ctx.separate_gpfdist_port = "gp1", 8081
    ctx.separate_gpfdist_ext_table_path = ext_path
    ctx.check_rowcount_after_insert = False

    exec_sqls = []
    monkeypatch.setattr(executor, "execute_new",
                        lambda ctx, loc, sql: exec_sqls.append(sql) or 1)
    monkeypatch.setattr(DataMigrationJob, "_find_available_port_and_start",
                        lambda *a: pytest.fail("started a gpfdist"))

    n = DataMigrationJob()._load_with_gpfdist(
        ctx, "s.t", None, "/srv/shared/s.t/None-None/split-0", _table_meta_c1c2(),
        "select count(*) from s.t", None, 0, "s.t", "|")

    assert n == 1
    create = [s for s in exec_sqls if "create external table" in s][0]
    assert "location ('%s')" % url in create


def _listen_in_gpfdist_range():
    for port in range(20000, 20101):
        server = socket.socket()
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.bind(("", port))
            server.listen(1)
            return server, port
        except OSError:
            server.close()
    pytest.skip("no free port in 20000-20100")


def test_port_of_a_finished_gpfdist_is_free_again(monkeypatch):
    # Every load starts a gpfdist and kills it. Its connections stay in TIME_WAIT for a minute;
    # if that counts as in use, about 100 loads in a minute use up all ports and the job fails.
    server, port = _listen_in_gpfdist_range()
    monkeypatch.setattr(random, "randint", lambda low, high: port - 20000)
    with server:
        assert DataMigrationJob._find_free_port() == -1     # still listening
        client = socket.create_connection(("127.0.0.1", port))
        conn, _ = server.accept()
        conn.close()                                        # the server closes first
        assert client.recv(1) == b""
        client.close()

    with socket.socket() as plain, pytest.raises(OSError):  # there is a TIME_WAIT
        plain.bind(("", port))
    assert DataMigrationJob._find_free_port() == port


def test_ensure_datalake_fdw_objects_builds_setup_ddl(monkeypatch):
    # The one-time setup creates the extension, wrapper (if absent), server and user
    # mapping with the server options from ctx (RPC port, auth, rpc protection).
    ctx = _ctx_online()
    ctx.hdfs_host = "nn1.example"
    ctx.hdfs_rpc_port = "9000"
    ctx.hdfs_auth_method = "simple"
    ctx.hadoop_rpc_protection = "authentication"
    ctx.dest_user = "gpadmin"
    ctx.hdfs_read_user = "dbadmin"      # read exported 0660 files as their owner

    sqls = []

    class _Cur:
        def execute(self, sql, *a):
            sqls.append(sql)

        def fetchone(self):
            return None          # wrapper absent -> create it

        def close(self):
            pass

    class _Conn:
        def cursor(self):
            return _Cur()

    monkeypatch.setattr(connection, "get_connection_new", lambda ctx, loc: _Conn())
    monkeypatch.setattr(connection, "close_connection_new", lambda c: None)

    DataMigrationJob()._ensure_datalake_fdw_objects(ctx)

    joined = " ".join(sqls)
    assert "CREATE EXTENSION IF NOT EXISTS datalake_fdw" in joined
    assert "CREATE FOREIGN DATA WRAPPER v2s_datalake_fdw HANDLER public.datalake_fdw_handler" in joined
    assert "DROP SERVER IF EXISTS v2s_hdfs_server CASCADE" in joined
    assert ("CREATE SERVER v2s_hdfs_server FOREIGN DATA WRAPPER v2s_datalake_fdw OPTIONS "
            "(protocol 'hdfs', hdfs_namenodes 'nn1.example', hdfs_port '9000', "
            "hdfs_auth_method 'simple', hadoop_rpc_protection 'authentication', "
            "data_transfer_protocol 'false')") in joined
    # mapping is FOR the dst role, but the HDFS read identity is the file owner
    assert "CREATE USER MAPPING FOR gpadmin SERVER v2s_hdfs_server OPTIONS (user 'dbadmin')" in joined


def test_do_it_hdfs_runs_datalake_fdw_setup_once(monkeypatch):
    # do_it must set up the shared datalake_fdw objects once for the hdfs way, before
    # the per-split work (so concurrent splits don't race on the shared server).
    ctx = _ctx_online()
    ctx.data_migration_way = "hdfs"
    ctx.include_table = "s.t"

    calls = {"setup": 0}
    monkeypatch.setattr(DataMigrationJob, "_ensure_datalake_fdw_objects",
                        lambda self, ctx: calls.__setitem__("setup", calls["setup"] + 1))
    # stop after setup: make the per-table processing a no-op by failing table meta read
    monkeypatch.setattr(executor, "get_table_meta",
                        lambda conn, t: (_ for _ in ()).throw(RuntimeError("stop after setup")))
    monkeypatch.setattr(connection, "get_connection", lambda ctx, loc: object())
    monkeypatch.setattr(connection, "close_connection", lambda ctx, loc: None)

    DataMigrationJob().do_it(ctx)
    assert calls["setup"] == 1
