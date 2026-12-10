#!/usr/bin/env python3
"""M7b live smoke: ONLINE data migration V25 -> SynxDB 4.5, real end-to-end.

Acceptance oracle for M7b. Unit tests prove the batching/clean/copy wiring with
fakes; this proves the whole online path actually moves rows correctly, via BOTH
load paths:

  Phase 1 — COPY FROM (psycopg2 copy_expert). Boundary values (backslash, embedded
  newline, literal '\\N', literal '\\.', NULL) must round-trip byte-for-byte: this
  is the point of the escape logic. Text format, so backslash/newline survive.

  Phase 2 — gpfdist external table (start gpfdist, CREATE EXTERNAL TABLE
  'gpfdist://...', INSERT INTO ... SELECT, check row count, drop). The target
  segments fetch over HTTP from this host's gpfdist, so the host IP must be
  reachable from the cluster — here the tool runs ON the SynxDB coordinator host
  (192.168.195.236), so it is. gpfdist's external table is CSV, which does not
  unescape backslash/newline, so Phase 2 uses benign values (no delimiter /
  backslash / newline in data); the escape round-trip is already proven by Phase 1.

Both phases: read_row_count=2 / load_batch_count=2 forces several read batches plus
a mid-stream load and a final flush, exercising the batch loop, and assert target
rows == source rows exactly.

NOT collected by pytest (filename ``live_smoke_*``). Creates and drops schema
``v2s_m7b`` on BOTH source and target (throwaway).

    V2S_SRC_PWD=... V2S_DST_PWD=... python3 tests/live_smoke_m7b.py

Exit 0 = all checks passed; non-zero = a check failed.
"""

import os
import sys
import tempfile
import shutil

# gpfdist is not on PATH on this box; start_gpf_dists calls bare "gpfdist".
os.environ["PATH"] = "/usr/local/synxdb4/bin:" + os.environ.get("PATH", "")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from vertica2synxdb import connection  # noqa: E402
from vertica2synxdb.context import JobContext  # noqa: E402
from vertica2synxdb.migrate.data.data_migration_job import DataMigrationJob  # noqa: E402

_SCHEMA = "v2s_m7b"
_FAILS = []

# Phase 1 (COPY FROM) boundary rows — exercise the escape round-trip.
_ROWS_BOUNDARY = [
    (1, "normal", "10.50"),
    (2, None, None),                      # NULL -> "\N" -> NULL
    (3, "has\\backslash", "1.00"),        # backslash -> \\ -> backslash
    (4, "line1\nline2", "2.00"),          # embedded newline -> \n -> newline
    (5, "literal-backslash-N:\\N", "3.00"),  # literal \N (not null)
    (6, "copy-end:\\.", "4.00"),          # literal \.
    (7, "mix \\ and \n and \\N end", "5.00"),
]

# Phase 2 (gpfdist / CSV) benign rows — no delimiter, backslash, or newline.
_ROWS_BENIGN = [
    (1, "alpha", "10.50"),
    (2, None, None),
    (3, "beta gamma", "30.25"),
    (4, "delta", "40.00"),
    (5, "epsilon", "50.50"),
]


def _env(name, default=None):
    return os.environ.get(name, default)


def check(label, cond, detail=""):
    status = "OK  " if cond else "FAIL"
    if not cond:
        _FAILS.append(label)
    print("  [%s] %s %s" % (status, label, ("-> " + detail) if detail else ""))


def _base_ctx():
    ctx = JobContext()
    ctx.source_host = _env("V2S_SRC_HOST", "10.14.6.202")
    ctx.source_port = _env("V2S_SRC_PORT", "30358")
    ctx.source_user = _env("V2S_SRC_USER", "dbadmin")
    ctx.source_pwd = _env("V2S_SRC_PWD", "Vertica123!")
    ctx.source_db_name = _env("V2S_SRC_DB", "vertdb")
    ctx.dest_host = _env("V2S_DST_HOST", "192.168.195.236")
    ctx.dest_port = _env("V2S_DST_PORT", "5432")
    ctx.dest_user = _env("V2S_DST_USER", "gpadmin")
    ctx.dest_pwd = _env("V2S_DST_PWD", "gpadmin")
    ctx.dest_db_name = _env("V2S_DST_DB", "gpadmin")

    ctx.mode = "online"
    ctx.target_table = None                   # identity table map (same name on target)
    ctx.data_migration_way = "select-together"
    ctx.column_value_separator = "|"
    ctx.column_value_separator_auto_adjust = False
    ctx.column_value_header = False
    ctx.extable_create_encoding = "UTF8"
    ctx.read_row_count = 2
    ctx.load_batch_count = 2
    ctx.data_parallel_min = 1
    ctx.data_parallel_max = 1
    ctx.do_datadir_cleanup = True
    ctx.truncate_before_load = True           # exercises clean-before-load wiring
    ctx.stat_column = None
    ctx.log_folder = "log"                     # gpfdist log dir derives from this
    return ctx


def _setup_src_table(src, table, rows):
    cur = src.cursor()
    cur.execute("create schema if not exists %s" % _SCHEMA)
    cur.execute("drop table if exists %s.%s cascade" % (_SCHEMA, table))
    cur.execute("create table %s.%s (id int, v varchar(200), n numeric(10,2))" % (_SCHEMA, table))
    ins = "insert into " + _SCHEMA + "." + table + " (id, v, n) values (%s, %s, %s)"
    for (i, v, n) in rows:
        cur.execute(ins, (i, v, n))
    src.commit()
    cur.close()


def _setup_dst_table(dst, table):
    cur = dst.cursor()
    cur.execute("create schema if not exists %s" % _SCHEMA)
    cur.execute("drop table if exists %s.%s cascade" % (_SCHEMA, table))
    cur.execute("create table %s.%s (id int, v varchar(200), n numeric(10,2)) distributed by (id)" % (_SCHEMA, table))
    cur.close()


def _verify(dst, table, rows, phase):
    cur = dst.cursor()
    cur.execute("select id, v, n from %s.%s order by id" % (_SCHEMA, table))
    target = cur.fetchall()
    cur.close()
    check("[%s] row count matches" % phase, len(target) == len(rows),
          "target=%d source=%d" % (len(target), len(rows)))
    tmap = {r[0]: (r[1], r[2]) for r in target}
    for (i, v, n) in rows:
        if i not in tmap:
            check("[%s] row id=%d present" % (phase, i), False)
            continue
        tv, tn = tmap[i]
        check("[%s] row id=%d value" % (phase, i), tv == v, "src=%r dst=%r" % (v, tv))
        exp = None if n is None else float(n)
        got = None if tn is None else float(tn)
        check("[%s] row id=%d numeric" % (phase, i), exp == got, "src=%r dst=%r" % (exp, got))


def run_phase(src, dst, ctx, table, rows, use_copy_from, work, phase):
    print("\n==== Phase: %s (table %s) ====" % (phase, table))
    _setup_src_table(src, table, rows)
    _setup_dst_table(dst, table)

    ctx.include_table = "%s.%s" % (_SCHEMA, table)
    ctx.load_with_copy_from = use_copy_from
    ctx.folder_root = work
    ctx.hdfs_folder_root = work
    ctx.folder_subdir = table
    ctx.input_folder_data = "input-data"
    if not use_copy_from:
        # gpfdist path. The gpfdist log dir is derived (folder_root/subdir/log_folder/gpfdist)
        # and is normally created at app startup (M10 entrypoint); create it here.
        ctx.check_rowcount_after_insert = True   # also verify the post-insert count check
        ctx.gpfdist_extra_options = None
        os.makedirs(ctx.get_gpfdist_log_dir(), exist_ok=True)
        os.environ["VT2HD_CONTAINER_HOST_IP"] = _env("V2S_DST_HOST", "192.168.195.236")

    ok = DataMigrationJob().do_it(ctx)
    check("[%s] do_it returned True" % phase, ok is True)
    _verify(dst, table, rows, phase)


def main():
    src = connection.get_connection_new(_base_ctx(), "src")
    dst = connection.get_connection_new(_base_ctx(), "dst")
    work = tempfile.mkdtemp(prefix="v2s_m7b_")
    try:
        # Phase 1: COPY FROM, boundary data (escape round-trip)
        run_phase(src, dst, _base_ctx(), "t_simple", _ROWS_BOUNDARY, True, work, "COPY-FROM")
        # Phase 2: gpfdist external table, benign data (CSV)
        run_phase(src, dst, _base_ctx(), "t_gpfd", _ROWS_BENIGN, False, work, "GPFDIST")
    finally:
        try:
            c = src.cursor(); c.execute("drop schema if exists %s cascade" % _SCHEMA); src.commit(); c.close()
        except Exception as e:
            print("  (source cleanup warning: %s)" % e)
        try:
            c = dst.cursor(); c.execute("drop schema if exists %s cascade" % _SCHEMA); c.close()
        except Exception as e:
            print("  (target cleanup warning: %s)" % e)
        connection.close_connection_new(src)
        connection.close_connection_new(dst)
        shutil.rmtree(work, ignore_errors=True)

    print("\n==== RESULT ====")
    if _FAILS:
        print("  FAILED: %s" % ", ".join(_FAILS))
        sys.exit(1)
    print("  all checks passed")


if __name__ == "__main__":
    main()
