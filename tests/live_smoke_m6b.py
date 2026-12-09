#!/usr/bin/env python3
"""M6b live smoke: schema migration (online) against REAL Vertica + SynxDB.

Acceptance oracle for milestone M6b. Unit tests prove the convert/execute wiring
with fakes; only this exercises the full online path end-to-end:

    V25 EXPORT_OBJECTS  ->  do_native_conversion (+ datatype/partition config)  ->
    executor.execute_sqls on the live SynxDB target  ->  real tables.

It drives ``SchemaMigrationJob.do_it`` exactly as production would, then verifies
on the target: the representative tables exist, their distribution keys match the
projection SEGMENTED-BY (deterministic super rule), rep_sales is list-partitioned,
and the Vertica-proprietary types were mapped to SynxDB-accepted types.

NOT collected by pytest (filename ``live_smoke_*``). Requires the ``v2s_m6`` schema
on the source V25 (built by tests/fixtures/vertica_export/build_rep_schema.py) and
drivers ``vertica-python`` + ``psycopg2``. Run with real credentials via env:

    V2S_SRC_HOST=10.14.6.202 V2S_SRC_PORT=30358 V2S_SRC_USER=dbadmin \
    V2S_SRC_PWD='...' V2S_SRC_DB=vertdb \
    V2S_DST_HOST=192.168.195.236 V2S_DST_PORT=5432 V2S_DST_USER=gpadmin \
    V2S_DST_PWD='...' V2S_DST_DB=gpadmin \
    python3 tests/live_smoke_m6b.py

Exit 0 = all checks passed; non-zero = a check failed (details on stderr).
It drops and rebuilds the ``v2s_m6`` schema ON THE TARGET only (never the source).
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import psycopg2  # noqa: E402

from vertica2synxdb import connection  # noqa: E402
from vertica2synxdb.context import JobContext  # noqa: E402
from vertica2synxdb.migrate.schema.schema_migration_job import SchemaMigrationJob  # noqa: E402

_CONFIG = os.path.join(os.path.dirname(__file__), "..", "config", "vertica25_datatype_map.json")
_SCHEMA = "v2s_m6"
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
    ctx.source_pwd = _env("V2S_SRC_PWD", required=True)
    ctx.source_db_name = _env("V2S_SRC_DB", "vertdb")

    ctx.dest_host = _env("V2S_DST_HOST", "192.168.195.236")
    ctx.dest_port = _env("V2S_DST_PORT", "5432")
    ctx.dest_user = _env("V2S_DST_USER", "gpadmin")
    ctx.dest_pwd = _env("V2S_DST_PWD", required=True)
    ctx.dest_db_name = _env("V2S_DST_DB", "gpadmin")

    # conversion config (datatype map verified against live SynxDB 4.5)
    cfg = json.load(open(_CONFIG))
    ctx.datatype = cfg["datatype-map"]
    ctx.datatype_v2 = cfg["datatype-map-v2"]
    ctx.do_add_collate_c = True
    ctx.v4x = False  # SynxDB 4.5 version() has no "Enterprise"
    # list-partition rule for the one partitioned representative table
    ctx.partition_rule = {
        "%s.rep_sales" % _SCHEMA: {
            "partition-type": "list",
            "partition-column-name": "statis_month",
            "partition-column-type": "string",
            "partition-column-value": "202601,202602,202603",
            "has-default-partition": "true",
        }
    }

    # online schema migration of the whole representative schema
    ctx.mode = "online"
    ctx.include_table = _SCHEMA  # EXPORT_OBJECTS('', 'v2s_m6') -> whole schema dump

    work = tempfile.mkdtemp(prefix="v2s-m6b-")
    ctx.folder_root = work
    ctx.folder_subdir = "model"
    ctx.input_folder_model = "in"
    ctx.output_folder_model = "out"
    os.makedirs(ctx.get_input_folder_model(), exist_ok=True)
    os.makedirs(ctx.get_output_folder_model(), exist_ok=True)
    print("work dir:", work)

    # clean the TARGET schema only (never the source)
    rule("clean target schema %s" % _SCHEMA)
    adm = psycopg2.connect(host=ctx.dest_host, port=int(ctx.dest_port), dbname=ctx.dest_db_name,
                           user=ctx.dest_user, password=ctx.dest_pwd)
    adm.autocommit = True
    adm.cursor().execute("DROP SCHEMA IF EXISTS %s CASCADE" % _SCHEMA)
    print("  dropped target schema", _SCHEMA)

    rule("run SchemaMigrationJob (online)")
    ok = SchemaMigrationJob().do_it(ctx)
    check("job do_it() returned True", ok is True, "result=%s" % ok)

    # ------------------------------------------------------------------ verify
    cur = adm.cursor()

    rule("tables exist on target")
    cur.execute("select table_name from information_schema.tables "
                "where table_schema=%s order by table_name", (_SCHEMA,))
    tables = [r[0] for r in cur.fetchall()]
    for t in ("rep_geo", "rep_pk", "rep_sales"):
        check("table %s created" % t, t in tables, "found=%s" % tables)

    rule("distribution keys (deterministic super-projection rule)")
    expect_dist = {
        "rep_sales": "DISTRIBUTED BY (id, statis_month, amount, qty, price, is_active, code, biz_date)",
        "rep_pk": "DISTRIBUTED BY (k)",
    }
    for t, want in expect_dist.items():
        cur.execute("select pg_get_table_distributedby(%s::regclass)", ("%s.%s" % (_SCHEMA, t),))
        got = cur.fetchone()[0]
        check("%s distribution key" % t, got == want, "got [%s]" % got)

    rule("rep_sales list partitions")
    cur.execute("select count(*) from pg_partitions where schemaname=%s and tablename='rep_sales'",
                (_SCHEMA,))
    npart = cur.fetchone()[0]
    check("rep_sales has 4 partitions (3 months + default)", npart == 4, "count=%s" % npart)

    rule("Vertica-proprietary types mapped")
    cur.execute("select column_name, data_type from information_schema.columns "
                "where table_schema=%s and table_name='rep_sales'", (_SCHEMA,))
    coltypes = dict(cur.fetchall())
    expect_types = {
        "id": "bigint",                       # int -> bigint
        "note": "text",                       # long varchar(60000) -> text
        "payload": "bytea",                   # varbinary(100) -> bytea
        "uid": "uuid",                        # uuid native
        "span": "interval",                   # interval native
        "created_tstz": "timestamp with time zone",  # timestamptz native
    }
    for col, want in expect_types.items():
        check("rep_sales.%s type" % col, coltypes.get(col) == want, "got %s" % coltypes.get(col))
    # geometry/geography modifier stripped (type exists via PostGIS)
    cur.execute("select column_name, udt_name from information_schema.columns "
                "where table_schema=%s and table_name='rep_geo' order by column_name", (_SCHEMA,))
    geo = dict(cur.fetchall())
    check("rep_geo.g is geometry", geo.get("g") == "geometry", "got %s" % geo.get("g"))
    check("rep_geo.gg is geography", geo.get("gg") == "geography", "got %s" % geo.get("gg"))

    rule("comments preserved")
    cur.execute("select obj_description(%s::regclass)", ("%s.rep_sales" % _SCHEMA,))
    tbl_comment = cur.fetchone()[0]
    check("rep_sales table comment", tbl_comment == "代表表_销售_vt", "got %s" % tbl_comment)

    adm.close()

    print("\n==== RESULT ====")
    if _FAILS:
        print("FAILED checks:", _FAILS)
        sys.exit(1)
    print("all M6b live checks passed")


if __name__ == "__main__":
    main()
