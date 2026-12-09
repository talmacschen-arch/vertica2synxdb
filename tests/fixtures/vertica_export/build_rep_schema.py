#!/usr/bin/env python3
"""Build the M6 representative schema in a live Vertica and dump its DDL.

Creates schema v2s_m6 with tables that exercise every M6 conversion path, then
captures `SELECT EXPORT_OBJECTS('', 'v2s_m6')` into rep_schema_v25.sql (the M6a
fixture). Idempotent: drops and recreates v2s_m6 each run. Credentials via env:

    V2S_SRC_HOST=10.14.6.202 V2S_SRC_PORT=30358 V2S_SRC_USER=dbadmin \
    V2S_SRC_PWD='Vertica123!' V2S_SRC_DB=vertdb \
    python3 tests/fixtures/vertica_export/build_rep_schema.py

Requires vertica-python. The representative schema is also left in the live DB
(persistent) so M6b online e2e can reuse it. Built/captured 2026-12-09 against
Vertica 25.3.0-8.
"""
import os
import sys

import vertica_python

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "rep_schema_v25.sql")

OBJECTS = [
    """create table v2s_m6.rep_sales(
        id int not null,
        statis_month varchar(6) not null,
        amount numeric(18,4),
        qty int default 0,
        price float,
        is_active boolean default true,
        code char(8),
        descr varchar(200),
        note long varchar(60000),
        payload varbinary(100),
        biz_date date,
        created_ts timestamp,
        created_tstz timestamptz,
        span interval,
        uid uuid
    ) partition by (rep_sales.statis_month)""",
    "create projection v2s_m6.rep_sales_unseg as "
    "select id, statis_month, amount from v2s_m6.rep_sales unsegmented all nodes",
    "create table v2s_m6.rep_geo(id int not null, g geometry, gg geography)",
    "create table v2s_m6.rep_pk(k int not null primary key, v varchar(20))",
    "comment on table v2s_m6.rep_sales is '代表表_销售_vt'",
    "comment on column v2s_m6.rep_sales.statis_month is '统计月份'",
    "comment on column v2s_m6.rep_sales.amount is '金额'",
]


def main():
    conn = vertica_python.connect(
        host=os.environ.get("V2S_SRC_HOST", "10.14.6.202"),
        port=int(os.environ.get("V2S_SRC_PORT", "30358")),
        user=os.environ.get("V2S_SRC_USER", "dbadmin"),
        password=os.environ["V2S_SRC_PWD"],
        database=os.environ.get("V2S_SRC_DB", "vertdb"),
        autocommit=True,
    )
    cur = conn.cursor()
    cur.execute("drop schema if exists v2s_m6 cascade")
    cur.execute("create schema v2s_m6")
    for ddl in OBJECTS:
        cur.execute(ddl)
    # Insert rows so Vertica materializes the auto SEGMENTED super projections
    # (they are created lazily on first DML; without this the dump has no
    # distribution-key source).
    cur.execute("insert into v2s_m6.rep_sales(id, statis_month, amount, qty) "
                "values (1,'202601',100.50,5)")
    cur.execute("insert into v2s_m6.rep_pk(k,v) values (1,'a')")
    cur.execute("select export_objects('', 'v2s_m6')")
    out = cur.fetchone()[0]
    conn.close()
    sys.stdout.write(out)
    sys.stdout.write("\n--- %d bytes; NOT written to %s (edit script to persist) ---\n"
                     % (len(out), OUT))


if __name__ == "__main__":
    main()
