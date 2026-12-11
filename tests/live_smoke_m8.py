#!/usr/bin/env python3
r"""M8 live smoke: DataComparisonJob, source Vertica 25 vs target SynxDB 4.5, real.

Builds the SAME table with the SAME data on both ends (schema v2s_m8), then runs
the real DataComparisonJob and checks two things that matter:

  1. identical data  -> do_it() returns True  (every per-table/per-value compare PASS)
  2. perturbed target -> do_it() returns False (the engine actually detects a diff)

Compare coverage exercised against live DBs:
  - compare-type `count`          -> count(*) on each side
  - compare-type `specificColumn` with compare-column `id,v` and algorithm `sum`:
      * id is a NUMBER column   -> sum(id)
      * v  is a STRING column   -> sum(length(v))   (the string branch)
    All three aggregates are INTEGER-valued, so they round-trip through
    data_utility.compare_value without the numeric-dot edge (that edge is a
    faithful property of compare_value, not something this smoke needs to probe).

The partition probes (is_partition_table / get_partition_column_name) run live too:
t_cmp is a plain table, so they must report "not partitioned" (native relkind path
on SynxDB 4.5, which has no pg_partition catalog).

    V2S_SRC_PWD=... V2S_DST_PWD=... python3 tests/live_smoke_m8.py

Exit 0 = all checks passed; non-zero = a check failed. Creates and drops schema
v2s_m8 on BOTH ends.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from vertica2synxdb import connection  # noqa: E402
from vertica2synxdb.context import JobContext  # noqa: E402
from vertica2synxdb.migrate.compare.data_comparison_job import DataComparisonJob  # noqa: E402

_SCHEMA = "v2s_m8"
_TABLE = "%s.t_cmp" % _SCHEMA
_FAILS = []

# id (int), v (varchar), amt (numeric). ASCII values; lengths sum to a known int.
_ROWS = [
    (1, "alpha", "10.50"),
    (2, "beta", "20.00"),
    (3, "gamma", "1.00"),
    (4, "delta", "2.00"),
    (5, "eps", "3.00"),
]
# sum(id) = 15 ; sum(length(v)) = 5+4+5+5+3 = 22 ; count(*) = 5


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
    ctx.include_table = _TABLE
    ctx.target_table = None            # table-map identity -> target == include_table
    ctx.compare_type = "count,specificColumn"
    ctx.compare_column = "id,v"
    ctx.compare_algorithm = "sum"
    ctx.compare_scale = "0"
    ctx.compare_last_n = "3"
    ctx.stat_column = None
    ctx.stat_column_value = None
    ctx.data_where_extra_expr_list = None
    ctx.do_total_row_count_if_count_one_column = False
    ctx.behavior_option_use_child_part_table_name = False
    return ctx


def _setup(src, dst):
    c = src.cursor()
    c.execute("create schema if not exists %s" % _SCHEMA)
    c.execute("drop table if exists %s cascade" % _TABLE)
    c.execute("create table %s (id int, v varchar(200), amt numeric(10,2))" % _TABLE)
    ins = "insert into " + _TABLE + " (id, v, amt) values (%s, %s, %s)"
    for (i, v, amt) in _ROWS:
        c.execute(ins, (i, v, amt))
    src.commit()
    c.close()

    c = dst.cursor()
    c.execute("drop schema if exists %s cascade" % _SCHEMA)
    c.execute("create schema %s" % _SCHEMA)
    c.execute("create table %s (id int, v varchar(200), amt numeric(10,2)) distributed by (id)" % _TABLE)
    ins = "insert into " + _TABLE + " (id, v, amt) values (%s, %s, %s)"
    for (i, v, amt) in _ROWS:
        c.execute(ins, (i, v, amt))
    c.close()


def main():
    ctx = _ctx()
    src = connection.get_connection_new(ctx, "src")
    dst = connection.get_connection_new(ctx, "dst")
    try:
        _setup(src, dst)

        print("\n==== phase 1: identical data -> expect PASS (do_it True) ====")
        ok = DataComparisonJob().do_it(ctx)
        check("identical data: do_it returned True", ok is True, "got %r" % ok)

        print("\n==== phase 2: perturb target (delete id=5) -> expect FAIL (do_it False) ====")
        c = dst.cursor()
        c.execute("delete from %s where id = 5" % _TABLE)
        c.close()
        ok2 = DataComparisonJob().do_it(ctx)
        check("perturbed target: do_it returned False", ok2 is False, "got %r" % ok2)
    finally:
        for name, conn, commit in (("source", src, True), ("target", dst, False)):
            try:
                c = conn.cursor()
                c.execute("drop schema if exists %s cascade" % _SCHEMA)
                if commit:
                    conn.commit()
                c.close()
            except Exception as e:
                print("  (%s cleanup warning: %s)" % (name, e))
        connection.close_connection_new(src)
        connection.close_connection_new(dst)

    print("\n==== RESULT ====")
    if _FAILS:
        print("  FAILED: %s" % ", ".join(_FAILS))
        sys.exit(1)
    print("  all checks passed")


if __name__ == "__main__":
    main()
