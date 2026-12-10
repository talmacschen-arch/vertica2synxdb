#!/usr/bin/env python3
"""M7a live smoke: data-migration dependency layer against REAL Vertica + SynxDB.

Acceptance oracle for milestone M7a. Unit tests prove the logic with fakes; this
exercises the two pieces that only a live DB can validate:

  1. ``executor.get_table_meta`` reads real column metadata from the SOURCE Vertica
     (schema ``v2s_m6.rep_sales``, built by the M6 fixture) via cursor.description,
     and the OID-based class-of-type test matches the real catalog types
     (char/varchar/long varchar -> string; int/float/numeric -> number; the rest
     neither).
  2. ``executor.is_partition_table`` / ``get_partition_column_name`` run the right
     catalog query on the TARGET and return the correct answer. This also proves the
     deliberate deviation from Java's ``isV4X()``: the probe
     ``_target_uses_legacy_partition_catalog`` correctly finds that SynxDB 4.5
     (Apache Cloudberry 2.5.5) has NO ``pg_partition`` catalog and so takes the
     PG14-native (relkind='p' / pg_partitioned_table) path. Had we kept Java's
     isV4X (False here) the legacy query would error ``relation "pg_partition" does
     not exist``.

NOT collected by pytest (filename ``live_smoke_*``). Source reads are read-only. On
the TARGET only, it creates and then drops a throwaway schema ``v2s_m7a_smoke``.

    V2S_SRC_HOST=10.14.6.202 V2S_SRC_PORT=30358 V2S_SRC_USER=dbadmin \
    V2S_SRC_PWD='...' V2S_SRC_DB=vertdb \
    V2S_DST_HOST=192.168.195.236 V2S_DST_PORT=5432 V2S_DST_USER=gpadmin \
    V2S_DST_PWD='...' V2S_DST_DB=gpadmin \
    python3 tests/live_smoke_m7a.py

Exit 0 = all checks passed; non-zero = a check failed (details on stderr).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from vertica2synxdb import connection  # noqa: E402
from vertica2synxdb.context import JobContext  # noqa: E402
from vertica2synxdb.sqlprocess import executor  # noqa: E402

_SRC_SCHEMA = "v2s_m6"
_DST_SCHEMA = "v2s_m7a_smoke"
_FAILS = []


def _env(name, default=None, required=False):
    val = os.environ.get(name, default)
    if required and not val:
        sys.exit("missing required env var %s" % name)
    return val


def rule(title):
    print("\n==== %s ====" % title)


def check(label, cond, detail=""):
    status = "OK  " if cond else "FAIL"
    if not cond:
        _FAILS.append(label)
    print("  [%s] %s %s" % (status, label, ("-> " + detail) if detail else ""))


def main():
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

    # ----- 1. get_table_meta on the SOURCE (read-only) ---------------------
    rule("get_table_meta reads source Vertica column metadata")
    src_conn = connection.get_connection_new(ctx, "src")
    try:
        tm = executor.get_table_meta(src_conn, "%s.rep_sales" % _SRC_SCHEMA)
    finally:
        connection.close_connection_new(src_conn)

    names = tm.get_col_names().split(",")
    check("rep_sales columns present", "statis_month" in names and "amount" in names,
          tm.get_col_names())

    def _is_string(col):
        cm = tm.get_col_meta(col)
        return cm is not None and cm.is_string_class_type()

    def _is_number(col):
        cm = tm.get_col_meta(col)
        return cm is not None and cm.is_number_class_type()

    # char(8)/varchar/long varchar -> string; int/float/numeric -> number; rest neither
    check("code (char) is string-class", _is_string("code"))
    check("descr (varchar) is string-class", _is_string("descr"))
    check("note (long varchar) is string-class", _is_string("note"))
    check("id (int) is number-class", _is_number("id"))
    check("price (float) is number-class", _is_number("price"))
    check("amount (numeric) is number-class", _is_number("amount"))
    check("uid (uuid) is neither",
          not _is_string("uid") and not _is_number("uid"))
    check("payload (varbinary) is neither",
          not _is_string("payload") and not _is_number("payload"))
    check("statis_month is NOT NULL (known)",
          tm.get_col_meta("statis_month").is_not_nullable() is True)

    # ----- 2. partition probes on the TARGET -------------------------------
    rule("is_partition_table / get_partition_column_name on target")
    dst = connection.get_connection(ctx, "dst")
    cur = dst.cursor()
    cur.execute("drop schema if exists %s cascade" % _DST_SCHEMA)
    cur.execute("create schema %s" % _DST_SCHEMA)
    cur.execute(
        "create table %s.part_t (id int, statis_month varchar(6), amt int) "
        "distributed by (id) partition by list (statis_month) "
        "(partition p_202401 values ('202401'), partition p_202402 values ('202402'))"
        % _DST_SCHEMA)
    cur.execute("create table %s.plain_t (id int, v varchar(20)) distributed by (id)"
                % _DST_SCHEMA)
    cur.close()

    legacy = executor._target_uses_legacy_partition_catalog(ctx)
    check("target has NO legacy pg_partition catalog (native)", legacy is False,
          "legacy=%s" % legacy)

    try:
        check("part_t is partitioned",
              executor.is_partition_table(ctx, "%s.part_t" % _DST_SCHEMA) is True)
        check("plain_t is NOT partitioned",
              executor.is_partition_table(ctx, "%s.plain_t" % _DST_SCHEMA) is False)
        check("part_t partition column = statis_month",
              executor.get_partition_column_name(ctx, "%s.part_t" % _DST_SCHEMA) == "statis_month")
        check("plain_t partition column = '' (none)",
              executor.get_partition_column_name(ctx, "%s.plain_t" % _DST_SCHEMA) == "")
    finally:
        cur = dst.cursor()
        cur.execute("drop schema if exists %s cascade" % _DST_SCHEMA)
        cur.close()

    rule("RESULT")
    if _FAILS:
        print("  FAILED checks: %s" % ", ".join(_FAILS))
        sys.exit(1)
    print("  all checks passed")


if __name__ == "__main__":
    main()
