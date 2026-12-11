#!/usr/bin/env python3
r"""M7c HDFS round-trip live smoke: Vertica 25 -> HDFS -> SynxDB 4.5, real e2e.

The hdfs data way is a round trip with two transports:
  - source write-out: Vertica EXPORT TO PARQUET over webhdfs (HTTP),
  - target read-in:    SynxDB imports via a datalake_fdw foreign table (HDFS RPC).

This drives the tool's real DataMigrationJob (way='hdfs') for one table and checks
the target rows equal the source rows. Requires an HDFS cluster reachable from BOTH
Vertica (webhdfs) and SynxDB (datalake_fdw RPC); on this env that needed a CoreDNS
record so the Vertica pod resolves the datanode hostname (see PORTING_PLAN risk #5).

    V2S_SRC_PWD=... V2S_DST_PWD=... python3 tests/live_smoke_m7c_hdfs.py

Exit 0 = all checks passed. Creates/drops schema v2s_m7h on both ends and writes
under /test/v2s_m7h on HDFS (cleaned up at the end).
"""

import os
import sys
import tempfile
import shutil
import subprocess

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from vertica2synxdb import connection  # noqa: E402
from vertica2synxdb.context import JobContext  # noqa: E402
from vertica2synxdb.migrate.data.data_migration_job import DataMigrationJob  # noqa: E402

_SCHEMA = "v2s_m7h"
_TABLE = "%s.t" % _SCHEMA
_HDFS_HOST = "10.14.3.201"
_HDFS_BASE = "/test/v2s_m7h"
_FAILS = []

_ROWS = [
    (1, "alpha", "10.50"),
    (2, "beta", "20.00"),
    (3, "gamma", "1.00"),
    (4, "delta", "2.00"),
    (5, "eps", "3.00"),
]


def _env(n, d=None):
    return os.environ.get(n, d)


def check(label, cond, detail=""):
    print("  [%s] %s %s" % ("OK  " if cond else "FAIL", label, ("-> " + detail) if detail else ""))
    if not cond:
        _FAILS.append(label)


def _hdfs(cmd):
    """Run an hdfs dfs command on the namenode host over SSH (cleanup/inspect)."""
    full = "ssh -o BatchMode=yes -o ConnectTimeout=8 root@%s 'hdfs dfs %s'" % (_HDFS_HOST, cmd)
    return subprocess.run(full, shell=True, capture_output=True, text=True, timeout=40)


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
    ctx.include_table = _TABLE
    ctx.target_table = None
    ctx.data_migration_way = "hdfs"
    ctx.column_value_separator = "|"
    ctx.column_value_separator_auto_adjust = False
    ctx.column_value_header = False
    ctx.read_row_count = 100
    ctx.load_batch_count = 1
    ctx.data_parallel_min = 1
    ctx.data_parallel_max = 1
    ctx.stat_column = None
    ctx.check_rowcount_after_insert = True

    # local staging (unused by the hdfs way beyond dir bookkeeping)
    ctx.input_folder_data = "data"
    # HDFS layout: hdfs_folder_root + folder_subdir + input_folder_data
    ctx.hdfs_folder_root = "/test"
    ctx.folder_subdir = _SCHEMA
    # export URL = hdfs://<cluster><path> ; cluster = host:webhdfs-http-port
    ctx.hdfs_folder_root_cluster_name = "%s:9870" % _HDFS_HOST
    ctx.hdfs_host = _HDFS_HOST            # datalake_fdw namenodes + delete host
    ctx.hdfs_port = "9870"               # webhdfs HTTP port (delete cmd)
    ctx.hdfs_rpc_port = "9000"           # datalake_fdw RPC port
    ctx.hdfs_auth_method = "simple"
    ctx.hadoop_rpc_protection = "authentication"
    ctx.hdfs_parquet_compression = "snappy"
    ctx.hdfs_tabledata_clean_action = "none"   # clean HDFS manually in finally
    ctx.hdfs_tabledata_clean_user = "dbadmin"
    return ctx


def main():
    ctx = _ctx()
    work = tempfile.mkdtemp(prefix="v2s_m7h_")
    ctx.folder_root = work

    src = connection.get_connection_new(ctx, "src")
    dst = connection.get_connection_new(ctx, "dst")
    try:
        # source table + data
        c = src.cursor()
        c.execute("create schema if not exists %s" % _SCHEMA)
        c.execute("drop table if exists %s cascade" % _TABLE)
        c.execute("create table %s (id int, v varchar(50), n numeric(10,2))" % _TABLE)
        ins = "insert into " + _TABLE + " (id, v, n) values (%s, %s, %s)"
        for r in _ROWS:
            c.execute(ins, r)
        src.commit()
        c.close()

        # target schema + empty table. NOTE: Vertica INT is 64-bit, so a faithful
        # Vertica->SynxDB migration maps it to bigint; the hdfs/parquet path reads the
        # INT64 column into the target's type via (LIKE target), so the target MUST be
        # bigint (an int4 target would silently corrupt the binary read).
        c = dst.cursor()
        c.execute("drop schema if exists %s cascade" % _SCHEMA)
        c.execute("create schema %s" % _SCHEMA)
        c.execute("create table %s (id bigint, v varchar(50), n numeric(10,2)) distributed by (id)" % _TABLE)
        c.close()

        # clean any stale HDFS export dir
        _hdfs("-rm -r -f %s" % _HDFS_BASE)

        print("\n==== DataMigrationJob.do_it (online, hdfs: Vertica EXPORT->HDFS->datalake_fdw) ====")
        ok = DataMigrationJob().do_it(ctx)
        check("do_it returned True", ok is True, "got %r" % ok)

        print("\n==== verify target rows == source rows ====")
        c = dst.cursor()
        c.execute("select id, v, n from %s order by id" % _TABLE)
        target = c.fetchall()
        c.close()
        check("row count matches", len(target) == len(_ROWS),
              "target=%d source=%d" % (len(target), len(_ROWS)))
        tmap = {r[0]: (r[1], float(r[2])) for r in target}
        for (i, v, n) in _ROWS:
            if i not in tmap:
                check("row id=%d present" % i, False)
                continue
            tv, tn = tmap[i]
            check("row id=%d value" % i, tv == v and abs(tn - float(n)) < 1e-9,
                  "src=(%r,%s) dst=(%r,%s)" % (v, n, tv, tn))
    finally:
        try:
            c = src.cursor(); c.execute("drop schema if exists %s cascade" % _SCHEMA); src.commit(); c.close()
        except Exception as e:
            print("  (src cleanup warn: %s)" % e)
        try:
            c = dst.cursor(); c.execute("drop schema if exists %s cascade" % _SCHEMA); c.close()
        except Exception as e:
            print("  (dst cleanup warn: %s)" % e)
        try:
            # drop the shared datalake_fdw server+wrapper created by the run
            c = dst.cursor()
            c.execute("drop server if exists v2s_hdfs_server cascade")
            c.execute("drop foreign data wrapper if exists v2s_datalake_fdw cascade")
            c.close()
        except Exception as e:
            print("  (fdw cleanup warn: %s)" % e)
        _hdfs("-rm -r -f %s" % _HDFS_BASE)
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
