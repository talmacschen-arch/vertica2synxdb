#!/usr/bin/env python3
"""M4 live smoke: connection + system db against REAL Vertica + SynxDB.

This is the acceptance oracle for milestone M4 (the first live-DB milestone).
Unit tests alone do NOT prove M4: a unit test that seeds its own sqlite state
does not exercise the Postgres wire path, and at least one real bug
(``0000-01-01`` -> Postgres ``DatetimeFieldOverflow`` in ``query_job``) is
invisible on sqlite because sqlite compares timestamps as plain strings.

NOT collected by pytest (filename is ``live_smoke_*``, not ``test_*``). Run it
by hand with real-cluster credentials supplied via environment variables:

    V2S_SRC_HOST=10.14.6.202 V2S_SRC_PORT=30358 V2S_SRC_USER=dbadmin \
    V2S_SRC_PWD='...' V2S_SRC_DB=vertdb \
    V2S_DST_HOST=192.168.195.236 V2S_DST_PORT=5432 V2S_DST_USER=gpadmin \
    V2S_DST_PWD=gpadmin V2S_DST_DB=gpadmin \
    python3 tests/live_smoke_m4.py

It exercises the production ``postgresql`` system-db path by creating a
DEDICATED throwaway database on the target (``V2S_META_DB``, default
``v2s_meta_smoke``) and dropping it at teardown, so it never collides with
user tables in the target database. Requires drivers: ``vertica-python`` and
``psycopg2``.

Exit code 0 = all checks passed; non-zero = a check failed (details on stderr).
"""

import json
import os
import sys
import uuid

# Make the package importable when run straight from a checkout.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import psycopg2  # noqa: E402

from vertica2synxdb import connection, sysdb  # noqa: E402
from vertica2synxdb.context import JobContext  # noqa: E402


def _env(name, default=None, required=False):
    val = os.environ.get(name, default)
    if required and not val:
        sys.exit("missing required env var %s" % name)
    return val


def rule(title):
    print("\n==== %s ====" % title)


def main():
    src_host = _env("V2S_SRC_HOST", required=True)
    src_port = _env("V2S_SRC_PORT", "5433")
    src_user = _env("V2S_SRC_USER", "dbadmin")
    src_pwd = _env("V2S_SRC_PWD", required=True)
    src_db = _env("V2S_SRC_DB", required=True)

    dst_host = _env("V2S_DST_HOST", required=True)
    dst_port = _env("V2S_DST_PORT", "5432")
    dst_user = _env("V2S_DST_USER", "gpadmin")
    dst_pwd = _env("V2S_DST_PWD", required=True)
    dst_db = _env("V2S_DST_DB", "gpadmin")

    meta_db = _env("V2S_META_DB", "v2s_meta_smoke")

    # Dedicated, isolated system-db database on the target (clean namespace).
    adm = psycopg2.connect(host=dst_host, port=int(dst_port), dbname=dst_db,
                           user=dst_user, password=dst_pwd)
    adm.autocommit = True
    ac = adm.cursor()
    ac.execute("drop database if exists %s" % meta_db)
    ac.execute("create database %s" % meta_db)
    print("created dedicated metadb database:", meta_db)

    ctx = JobContext()
    ctx.source_host, ctx.source_port = src_host, src_port
    ctx.source_user, ctx.source_pwd, ctx.source_db_name = src_user, src_pwd, src_db
    ctx.dest_host, ctx.dest_port = dst_host, dst_port
    ctx.dest_user, ctx.dest_pwd, ctx.dest_db_name = dst_user, dst_pwd, dst_db
    ctx.use_meta_db = True
    ctx.password_encrypted = False
    ctx.metadb = {
        "metadb-type": "postgresql",
        "metadb-url": "postgresql://%s:%s/%s" % (dst_host, dst_port, meta_db),
        "metadb-user": dst_user,
        "metadb-pwd": dst_pwd,
    }
    ctx.job_id = "smoke-" + uuid.uuid4().hex[:12]
    ctx.config_file_name = "/tmp/v2s-smoke/config/root.json"

    try:
        rule("build_connect_spec (pure shaping)")
        for loc in ("src", "dst", "meta"):
            spec = connection.build_connect_spec(ctx, loc)
            shown = {k: ("***" if k == "password" else v) for k, v in spec.kwargs.items()}
            print(loc, "-> driver=%s dialect=%s kwargs=%s post=%s"
                  % (spec.driver, spec.dialect, shown, spec.post_connect_sql))
        assert connection.meta_dialect(ctx) == "postgresql"

        rule("live SOURCE connection (Vertica)")
        conn = connection.get_connection_new(ctx, "src")
        cur = conn.cursor()
        cur.execute("select version()")
        print("version:", cur.fetchone()[0])
        cur.close()
        connection.close_connection_new(conn)

        rule("live DEST connection (SynxDB / Cloudberry)")
        conn = connection.get_connection_new(ctx, "dst")
        cur = conn.cursor()
        cur.execute("select version()")
        print("version:", cur.fetchone()[0][:60], "...")
        cur.close()
        connection.close_connection_new(conn)

        rule("sysdb.init (create jobs table + version())")
        sysdb.init(ctx)

        rule("sysdb.add_job (real write)")
        sysdb.add_job(ctx, "smoke_op", "schema", src_db, dst_db, "t_demo")

        rule("sysdb.query_job (real read-back of the inprogress row)")
        rows = [r for r in json.loads(
            sysdb.query_job(ctx, "smoke_op", "schema", src_db, dst_db, "t_demo", ""))
            if r["jobId"] == ctx.job_id]
        print(json.dumps(rows, indent=2))
        assert len(rows) == 1, "inserted job row not found via query_job"
        assert rows[0]["jobExecutionState"] == "inprogress"

        rule("sysdb.update_job -> success")
        sysdb.update_job(ctx, ctx.job_id, "success")
        row = [r for r in json.loads(
            sysdb.query_job(ctx, "smoke_op", "schema", src_db, dst_db, "t_demo", ""))
            if r["jobId"] == ctx.job_id][0]
        print(json.dumps(row, indent=2))
        assert row["jobExecutionState"] == "success"
        assert row["jobEndDate"] not in (None, "None"), "end timestamp not set"

        rule("sysdb.query_job with FROM-TO date range (YYYYMMDD-YYYYMMDD)")
        import datetime
        y = datetime.date.today().year
        hit = len([r for r in json.loads(
            sysdb.query_job(ctx, "", "", "", "", "", "%d0101-%d0101" % (y, y + 1)))
            if r["jobId"] == ctx.job_id])
        miss = len([r for r in json.loads(
            sysdb.query_job(ctx, "", "", "", "", "", "%d0101-%d0101" % (y - 2, y - 1)))
            if r["jobId"] == ctx.job_id])
        print("in-range -> %d ; out-of-range -> %d" % (hit, miss))
        assert hit == 1 and miss == 0, "date-range filter wrong (hit=%d miss=%d)" % (hit, miss)

        rule("sysdb.get_operator_list")
        ops = sysdb.get_operator_list(ctx)
        print("operators:", repr(ops))
        assert "smoke_op" in (ops or "")

        print("\n>>> M4 LIVE SMOKE: ALL CHECKS PASSED <<<")
    finally:
        rule("teardown")
        ac.execute("drop database if exists %s" % meta_db)
        print("dropped metadb database:", meta_db)
        ac.close()
        adm.close()


if __name__ == "__main__":
    main()
