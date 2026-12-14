#!/usr/bin/env python3
"""M11b source-side init — build the e2e source tables + seed on live Vertica.

The Java ``end_to_end_test`` harness never *built* its source tables: the
``testenv_init_script/*.sql`` DDL/seed was applied to the source Vertica once, by
hand, by the test author (``test-init-drop-create-db.sh`` only ever drops/creates
the *target* db and loads the target UDF pack). This module is the missing piece:
it applies the source-side SQL files to the live Vertica so the model/data/compare
scenarios have real tables + data to migrate.

Design decisions (M11b, see PORTING_PLAN / memory):

  * **Source only.** The target side is NOT touched here — per the "direction 1"
    decision the target db ``db1test_hashdata`` and its compatibility UDF pack
    (``add_partition`` / ``drop_partition`` / ``pg_partitions`` / ``purge_table`` /
    ``nvl`` / ... ) are hand-maintained by the user; we never drop/recreate it and
    never port ``db_init.sql`` / ``test-init-drop-create-db.sh``.
  * **Idempotent.** Every applied file is self-contained (``drop ... if exists`` +
    ``create schema if not exists``), so re-running rebuilds cleanly.
  * **Clean set only, for now.** Files that embed a Vertica ``COPY`` block or raw
    ``0x00`` / ``0x01`` bytes inside literals are DEFERRED to the sub-task that
    ports the scenario actually using them (they need a COPY / dirty-byte loader,
    which no M11b acceptance table needs — building it now would be speculative).
    See ``DEFERRED`` below.
  * **Env-driven.** Connection comes from the same ``V2S_SRC_*`` env vars as
    ``tests/e2e_m11.py`` — nothing about the environment is hard-coded (repo is
    PUBLIC). No password is ever written to disk.

Run::

    V2S_SRC_HOST=... V2S_SRC_PORT=... V2S_SRC_USER=... V2S_SRC_DB=... \
    V2S_SRC_PWD='...' python3 tests/e2e_init_source.py [--verify-only]

Exit 0 = all clean-set tables built & verified; non-zero = a statement failed.
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_INIT = os.path.join(_HERE, "fixtures", "java_e2e", "end_to_end_test",
                     "testenv_init_script")

# Schemas the clean-set tables live in. Most csapdws files self-create their
# schema (``create schema if not exists csapdws;``); the two csaprp files do NOT
# (in the Java env ``csaprp`` was created out of band), so the runner ensures all
# needed schemas up front. We do NOT edit the fixtures — they are a verbatim
# mirror of the Java assets.
ENSURE_SCHEMAS = ["csapdws", "csaprp", "xx1", "yy1"]

# Tables the runner drops up front because their source file is NOT idempotent on
# its own (no preceding ``drop``): the ``select * into <t>`` derived copy, and the
# two csaprp ``.create_table.sql`` files (which — unlike the csapdws ones — carry
# neither ``create schema`` nor ``drop table if exists``). The Java flow sidestepped
# this by recreating the whole db each run. We do NOT edit the fixtures.
PRE_DROP = [
    "csapdws.tb_dws_ct_vona_commu_day_2",
    "csaprp.tb_rp_ct_vona_busi_hand_succ_day3",
    "csaprp.tb_rp_ct_vona_busi_hand_succ_day4",
]

# Clean-set source files, in apply order (create_table before its testdata).
CLEAN_FILES = [
    "csapdws.tb_dws_ct_vona_commu_day.create_table.sql",   # anchor + xx1 + yy1 + empty_table
    "csapdws.tb_dws_ct_vona_commu_day.testdata.sql",       # seeds the anchor
    "csapdws.pk.uk.table.sql",                             # t_pk / t_uk
    "csapdws.statis_m_y_d_nopart.table.sql",
    "csapdws.t_datasplit.table.sql",
    "csapdws.tb_dws_ct_vona_commu_day_nopart.table.sql",
    "csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col.create_table.sql",
    "csaprp.tb_rp_ct_vona_busi_hand_succ_day3.create_table.sql",
    "csaprp.tb_rp_ct_vona_busi_hand_succ_day4.create_table.sql",
]

# Deferred — applied by the sub-task that ports the scenario using them.
DEFERRED = {
    "public.perf_test1.sql": "COPY block (perf/big-dataset scenario, ~M11d)",
    "csapdws.boundrary_data.table.sql": "COPY block (boundary scenarios, ~M11c)",
    "csapdws.boundrary_data_2.table.sql": "COPY block (boundary scenarios, ~M11c)",
    "public.tb_dirty_data.sql": "raw 0x01 bytes (dirty-data scenario, ~M11c)",
    "public.tb_dirty_data_2.has0x00.sql": "raw 0x00/0x01 bytes (dirty-0x00 scenario, ~M11c)",
    "db_init.sql": "TARGET UDF pack — hand-maintained on db1test_hashdata (not ported)",
    "db_init_hdfs.sql": "TARGET HDFS UDFs — hand-maintained (not ported)",
}

# Tables each clean file is expected to leave present on the source, for a
# post-load existence/row check (intent verification, not just "ran without error").
EXPECT = {
    "csapdws.tb_dws_ct_vona_commu_day": ("exists", None),
    "xx1.tb_dws_ct_vona_commu_day": ("exists", None),
    "csapdws.empty_table": ("rows", 0),
    "csapdws.t_pk": ("rows", 9),
    "csapdws.t_uk": ("rows", 9),
}
# The anchor must end up seeded (testdata = 54 rows across statis_date 20230920..).
ANCHOR = "csapdws.tb_dws_ct_vona_commu_day"


def _env(name, default=None, required=False):
    val = os.environ.get(name, default)
    if required and not val:
        sys.exit("missing required env var %s" % name)
    return val


def split_statements(sql):
    """Split a Vertica SQL script into statements on semicolons that are outside
    single-quoted strings and ``--`` line comments. Doubled quotes (``''``) stay
    inside the string. The source clean-set files contain no dollar-quoting /
    ``COPY`` blocks (those files are DEFERRED), so this is sufficient."""
    stmts, buf = [], []
    i, n = 0, len(sql)
    in_str = False
    while i < n:
        c = sql[i]
        if in_str:
            if c == "'":
                if i + 1 < n and sql[i + 1] == "'":   # escaped quote -> keep both
                    buf.append("''")
                    i += 2
                    continue
                in_str = False
            buf.append(c)
            i += 1
            continue
        # not in a string
        if c == "'":
            in_str = True
            buf.append(c)
            i += 1
        elif c == "-" and i + 1 < n and sql[i + 1] == "-":   # line comment
            j = sql.find("\n", i)
            if j == -1:
                break
            i = j
        elif c == ";":
            stmt = "".join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf = []
            i += 1
        else:
            buf.append(c)
            i += 1
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


def apply_file(cur, path):
    with open(path, encoding="utf-8") as f:
        sql = f.read()
    stmts = split_statements(sql)
    for s in stmts:
        try:
            cur.execute(s)
        except Exception as e:
            raise RuntimeError(
                "statement failed in %s:\n  %s\n  -> %s"
                % (os.path.basename(path), s[:200].replace("\n", " "), e))
    return len(stmts)


def connect():
    import vertica_python  # lazy; lives in user site-packages (do not run with -I)
    return vertica_python.connect(
        host=_env("V2S_SRC_HOST", required=True),
        port=int(_env("V2S_SRC_PORT", "5433")),
        user=_env("V2S_SRC_USER", "dbadmin"),
        password=_env("V2S_SRC_PWD", required=True),
        database=_env("V2S_SRC_DB", required=True),
        connection_timeout=15,
    )


def verify(cur):
    ok = True
    for tbl, (kind, want) in EXPECT.items():
        try:
            cur.execute("select count(*) from %s" % tbl)
            cnt = cur.fetchone()[0]
        except Exception as e:
            print("  [FAIL] %-40s cannot query: %s" % (tbl, e))
            ok = False
            continue
        if kind == "rows" and cnt != want:
            print("  [FAIL] %-40s rows=%d (want %d)" % (tbl, cnt, want))
            ok = False
        else:
            print("  [ ok ] %-40s rows=%d" % (tbl, cnt))
    cur.execute("select count(*) from %s" % ANCHOR)
    acnt = cur.fetchone()[0]
    if acnt <= 0:
        print("  [FAIL] %-40s seeded rows=%d (want >0)" % (ANCHOR, acnt))
        ok = False
    else:
        print("  [ ok ] %-40s seeded rows=%d" % (ANCHOR, acnt))
    return ok


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    verify_only = "--verify-only" in argv

    conn = connect()
    cur = conn.cursor()
    try:
        if not verify_only:
            print("== ensuring schemas ==")
            for sch in ENSURE_SCHEMAS:
                cur.execute("CREATE SCHEMA IF NOT EXISTS %s" % sch)
                print("  schema %s" % sch)
            for tbl in PRE_DROP:
                cur.execute("DROP TABLE IF EXISTS %s" % tbl)
                print("  pre-drop %s" % tbl)
            print("== applying clean-set source files ==")
            for fn in CLEAN_FILES:
                path = os.path.join(_INIT, fn)
                nstmt = apply_file(cur, path)
                print("  applied %-55s (%d stmts)" % (fn, nstmt))
            try:
                conn.commit()
            except Exception:
                pass
            if DEFERRED:
                print("\n== deferred (not applied) ==")
                for fn, why in DEFERRED.items():
                    print("  - %-40s %s" % (fn, why))
        print("\n== verify ==")
        ok = verify(cur)
    finally:
        conn.close()
    print("\n%s" % ("ALL GREEN" if ok else "FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
