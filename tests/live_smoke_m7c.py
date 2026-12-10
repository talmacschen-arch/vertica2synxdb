#!/usr/bin/env python3
r"""M7c live smoke: the select-vsql read path, V25 -> SynxDB 4.5, real end-to-end.

M7c added three paths: select-vsql (live-testable), hdfs (PORT-ONLY, no Hadoop
here), and offline mode. This smoke exercises the live one.

select-vsql reads the source by running the `vsql` CLI as a subprocess with
`-o <file>`; the escaping that makes special characters survive is done IN SQL
(get_escape_col_query_str: backslash -> \\, newline -> \n) rather than in Python,
and NULL is written as \N via `-P null='\N'`. The file is then loaded with
COPY FROM. So the boundary round-trip should hold on this path too — that is what
this test proves.

read_row_count/load_batch_count are irrelevant here (vsql writes one file). Uses a
benign separator '|' (data avoids it). Creates and drops schema v2s_m7c on BOTH
ends.

    V2S_SRC_PWD=... V2S_DST_PWD=... python3 tests/live_smoke_m7c.py

Exit 0 = all checks passed; non-zero = a check failed.
"""

import os
import sys
import tempfile
import shutil

os.environ["PATH"] = "/usr/local/bin:" + os.environ.get("PATH", "")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from vertica2synxdb import connection  # noqa: E402
from vertica2synxdb.context import JobContext  # noqa: E402
from vertica2synxdb.migrate.data.data_migration_job import DataMigrationJob  # noqa: E402

_SCHEMA = "v2s_m7c"
_FAILS = []

# boundary rows (no '|' — that is the field separator). vsql escapes in SQL.
_ROWS = [
    (1, "normal", "10.50"),
    (2, None, None),                      # NULL -> \N -> NULL
    (3, "has\\backslash", "1.00"),        # backslash -> \\ -> backslash
    (4, "line1\nline2", "2.00"),          # embedded newline -> \n -> newline
    (5, "literal \\N here", "3.00"),      # literal \N (not null)
    (6, "copy end \\.", "4.00"),          # literal \.
]


def _env(name, default=None):
    return os.environ.get(name, default)


def check(label, cond, detail=""):
    status = "OK  " if cond else "FAIL"
    if not cond:
        _FAILS.append(label)
    print("  [%s] %s %s" % (status, label, ("-> " + detail) if detail else ""))


def _ctx():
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
    ctx.include_table = "%s.t_vsql" % _SCHEMA
    ctx.target_table = None
    ctx.data_migration_way = "select-vsql"
    ctx.load_with_copy_from = True
    ctx.column_value_separator = "|"
    ctx.column_value_separator_auto_adjust = False
    ctx.column_value_header = False
    ctx.extable_create_encoding = "UTF8"
    ctx.read_row_count = 100
    ctx.load_batch_count = 1
    ctx.data_parallel_min = 1
    ctx.data_parallel_max = 1
    ctx.do_datadir_cleanup = True
    ctx.truncate_before_load = True
    ctx.stat_column = None
    ctx.log_folder = "log"           # vsql writes its command script here
    # This box reaches V25 via a K8s LB; vsql's -C (load balancing) redirects to an
    # unreachable backend and its SSL negotiation times out. The Python driver does not
    # use -C. Turn it off so vsql connects (default True preserves Java behaviour).
    ctx.vsql_load_balance = False
    return ctx


def main():
    ctx = _ctx()
    work = tempfile.mkdtemp(prefix="v2s_m7c_")
    ctx.folder_root = work
    ctx.hdfs_folder_root = work
    ctx.folder_subdir = "run"
    ctx.input_folder_data = "input-data"
    os.makedirs(ctx.get_log_folder(), exist_ok=True)

    src = connection.get_connection_new(ctx, "src")
    dst = connection.get_connection_new(ctx, "dst")
    try:
        c = src.cursor()
        c.execute("create schema if not exists %s" % _SCHEMA)
        c.execute("drop table if exists %s.t_vsql cascade" % _SCHEMA)
        c.execute("create table %s.t_vsql (id int, v varchar(200), n numeric(10,2))" % _SCHEMA)
        ins = "insert into " + _SCHEMA + ".t_vsql (id, v, n) values (%s, %s, %s)"
        for (i, v, n) in _ROWS:
            c.execute(ins, (i, v, n))
        src.commit(); c.close()

        c = dst.cursor()
        c.execute("drop schema if exists %s cascade" % _SCHEMA)
        c.execute("create schema %s" % _SCHEMA)
        c.execute("create table %s.t_vsql (id int, v varchar(200), n numeric(10,2)) distributed by (id)" % _SCHEMA)
        c.close()

        print("\n==== DataMigrationJob.do_it (online, select-vsql) ====")
        ok = DataMigrationJob().do_it(ctx)
        check("do_it returned True", ok is True)

        print("\n==== verify target rows == source rows (vsql escaping round-trips) ====")
        c = dst.cursor()
        c.execute("select id, v, n from %s.t_vsql order by id" % _SCHEMA)
        target = c.fetchall(); c.close()
        check("row count matches", len(target) == len(_ROWS),
              "target=%d source=%d" % (len(target), len(_ROWS)))
        tmap = {r[0]: (r[1], r[2]) for r in target}
        for (i, v, n) in _ROWS:
            if i not in tmap:
                check("row id=%d present" % i, False); continue
            tv, tn = tmap[i]
            check("row id=%d value" % i, tv == v, "src=%r dst=%r" % (v, tv))
            exp = None if n is None else float(n)
            got = None if tn is None else float(tn)
            check("row id=%d numeric" % i, exp == got, "src=%r dst=%r" % (exp, got))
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
        print("  FAILED: %s" % ", ".join(_FAILS)); sys.exit(1)
    print("  all checks passed")


if __name__ == "__main__":
    main()
