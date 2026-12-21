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
    decision the target db ``db1test_synxdb`` and its compatibility UDF pack
    (``add_partition`` / ``drop_partition`` / ``pg_partitions`` / ``purge_table`` /
    ``nvl`` / ... ) are hand-maintained by the user; we never drop/recreate it and
    never port ``db_init.sql`` / ``test-init-drop-create-db.sh``.
  * **Idempotent.** Every applied file is self-contained (``drop ... if exists`` +
    ``create schema if not exists``), so re-running rebuilds cleanly.
  * **Two loaders (M11c-3).** The clean-set files are applied with
    ``vertica_python`` (the :func:`split_statements` path). The boundary / dirty
    fixtures are applied instead with **``vsql -f``** (``VSQL_FILES``) — faithfully
    reproducing how the Java author built those source tables by hand. This is not
    cosmetic: ``tb_dirty_data_2`` embeds a raw ``0x00`` byte that cannot be sent
    over the ``vertica_python`` text protocol at all (it fails with
    ``Invalid message format`` / ``pq_getmsgend``), whereas ``vsql -f`` loads it
    (Vertica then returns the byte as ``0xff`` on read-back — exactly the behaviour
    the ``0x00`` scenario exercises). ``tb_dirty_data`` (``0x01``) and the two
    ``boundrary_data`` tables are *insert* scripts (not ``COPY`` blocks, despite an
    older note) and load either way; they go through ``vsql`` too so there is one
    uniform dirty-data path.
  * **A third loader (M11d).** ``public.perf_test1`` — the wide (52-col) big-dataset
    / migration-way table — is built by :func:`load_perf_test1`: CREATE from the
    committed fixture, then bulk-load ``V2S_PERF_ROWS`` generated rows with Vertica
    ``COPY FROM STDIN`` (the port of the Java manual CSV-COPY step; that 10k-row CSV
    was never committed). Still DEFERRED: only the target-side ``db_init*``
    (hand-maintained on ``db1test_synxdb``, never ported). See ``DEFERRED`` below.
  * **Env-driven.** Connection comes from the same ``V2S_SRC_*`` env vars as
    ``tests/e2e_m11.py`` — nothing about the environment is hard-coded (repo is
    PUBLIC). No password is ever written to disk.

Run::

    V2S_SRC_HOST=... V2S_SRC_PORT=... V2S_SRC_USER=... V2S_SRC_DB=... \
    V2S_SRC_PWD='...' python3 tests/e2e_init_source.py [--verify-only]

Exit 0 = all clean-set tables built & verified; non-zero = a statement failed.
"""

import os
import subprocess
import sys
from datetime import datetime, timedelta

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

# Boundary / dirty source files, applied via ``vsql -f`` (not vertica_python):
# these are *insert* scripts carrying backslash escapes, embedded newlines and raw
# control bytes (0x01, and — in tb_dirty_data_2 — 0x00, which the vertica_python
# text protocol cannot carry). vsql loads all of them, mirroring how the Java
# author built these source tables by hand. Applied after CLEAN_FILES.
VSQL_FILES = [
    "csapdws.boundrary_data.table.sql",      # csapdws.t_boundrary_data
    "csapdws.boundrary_data_2.table.sql",    # csapdws.t_boundrary_data_2
    "public.tb_dirty_data.sql",              # public.tb_dirty_data (0x01)
    "public.tb_dirty_data_2.has0x00.sql",    # public.tb_dirty_data_2 (0x00 + 0x01)
]

# Deferred — applied by the sub-task that ports the scenario using them.
DEFERRED = {
    "db_init.sql": "TARGET UDF pack — hand-maintained on db1test_synxdb (not ported)",
    "db_init_hdfs.sql": "TARGET HDFS UDFs — hand-maintained (not ported)",
}

# The wide COPY-loaded big-dataset table (M11d big_dataset / migration-way
# scenario). Its committed fixture ``public.perf_test1.sql`` only CREATEs the
# table (the ``copy perf_test1 from '...1w.csv'`` line is a comment, and that
# 10k-row CSV was never in the repo). :func:`load_perf_test1` creates it and then
# bulk-loads ``V2S_PERF_ROWS`` generated rows with Vertica ``COPY FROM STDIN`` —
# the port of the Java manual CSV-COPY step. Kept modest by default (wiring /
# migration-way coverage, not a perf benchmark); override with V2S_PERF_ROWS.
PERF_FILE = "public.perf_test1.sql"
PERF_TABLE = "public.perf_test1"

# Tables each clean file is expected to leave present on the source, for a
# post-load existence/row check (intent verification, not just "ran without error").
EXPECT = {
    "csapdws.tb_dws_ct_vona_commu_day": ("exists", None),
    "xx1.tb_dws_ct_vona_commu_day": ("exists", None),
    "csapdws.empty_table": ("rows", 0),
    "csapdws.t_pk": ("rows", 9),
    "csapdws.t_uk": ("rows", 9),
    # VSQL_FILES baselines — row counts captured from a real vsql load on live
    # Vertica 25.3 (do NOT pre-assume; these were observed). count(*) does not
    # decode c2, so the 0x00 bytes in tb_dirty_data_2 do not break the check.
    "csapdws.t_boundrary_data": ("rows", 43),
    "csapdws.t_boundrary_data_2": ("rows", 41),
    "public.tb_dirty_data": ("rows", 6),
    "public.tb_dirty_data_2": ("rows", 13),
}
# perf_test1 is COPY-loaded with a configurable row count; assert exactly what we
# generated. (Read from env at module load, not via _env, which is defined below.)
EXPECT[PERF_TABLE] = ("rows", int(os.environ.get("V2S_PERF_ROWS", "2000")))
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


def apply_file_vsql(path):
    """Apply a source file through the native ``vsql`` client (not vertica_python).

    Needed for the boundary / dirty fixtures: ``tb_dirty_data_2`` carries a raw
    ``0x00`` byte that the vertica_python text protocol cannot transmit (it fails
    with ``Invalid message format`` / ``pq_getmsgend``), while ``vsql -f`` loads
    the whole file. ``ON_ERROR_STOP=1`` makes any failed statement fail the file
    (non-zero return) so a partial load is never silently reported as success.

    The password is passed only through the child's ``VSQL_PASSWORD`` env, never
    on argv (so it never appears in ``ps``). Binary path is ``V2S_VSQL_BIN``
    (default ``/usr/local/bin/vsql``, overridable)."""
    vsql = _env("V2S_VSQL_BIN", "/usr/local/bin/vsql")
    child_env = dict(os.environ)
    child_env["VSQL_PASSWORD"] = _env("V2S_SRC_PWD", required=True)
    cmd = [
        vsql,
        "-h", _env("V2S_SRC_HOST", required=True),
        "-p", _env("V2S_SRC_PORT", "5433"),
        "-U", _env("V2S_SRC_USER", "dbadmin"),
        "-d", _env("V2S_SRC_DB", required=True),
        "-v", "ON_ERROR_STOP=1",
        "-f", path,
    ]
    # Capture as bytes: a dirty-data file's trailing SELECT can print non-UTF-8
    # bytes that would break text-mode decoding of the child's stdout.
    r = subprocess.run(cmd, env=child_env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise RuntimeError(
            "vsql failed on %s (rc=%d):\n  stdout: %s\n  stderr: %s"
            % (os.path.basename(path), r.returncode,
               r.stdout[-800:].decode("utf-8", "replace"),
               r.stderr[-800:].decode("utf-8", "replace")))


def _perf_rows():
    return int(_env("V2S_PERF_ROWS", "2000"))


def load_perf_test1(cur):
    """Build the wide COPY-loaded source table ``public.perf_test1`` (M11d
    big-dataset / migration-way scenario). First CREATE it from the committed
    fixture (its only live statements are ``drop table if exists`` + ``create
    table``; the ``copy ... from '...1w.csv'`` line is a comment), then generate
    ``V2S_PERF_ROWS`` deterministic rows and bulk-load them with Vertica ``COPY
    FROM STDIN`` — the port of the Java manual CSV-COPY step (that 10k-row CSV was
    never committed). Deterministic, so a re-run (drop+create+reload) is
    idempotent. Returns the row count loaded.

    Schema (52 cols): ``id`` int, ``c1..c50`` (odd = varchar, even = int),
    ``last_update`` timestamp. Generated values carry no comma/newline, so plain
    comma-delimited COPY with no quoting is safe."""
    apply_file(cur, os.path.join(_INIT, PERF_FILE))     # drop + create
    n = _perf_rows()
    base = datetime(2023, 11, 22, 0, 0, 0)
    lines = []
    for i in range(1, n + 1):
        row = [str(i)]
        for c in range(1, 51):
            # odd c-columns are varchar, even ones are int (see fixture DDL)
            row.append("v%d_%d" % (i, c) if c % 2 == 1 else str(i * 100 + c))
        row.append((base + timedelta(seconds=i)).strftime("%Y-%m-%d %H:%M:%S"))
        lines.append(",".join(row))
    cur.copy("COPY %s FROM STDIN DELIMITER ','" % PERF_TABLE, "\n".join(lines) + "\n")
    return n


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
            print("== applying boundary/dirty source files (via vsql) ==")
            for fn in VSQL_FILES:
                path = os.path.join(_INIT, fn)
                apply_file_vsql(path)
                print("  applied %-55s (vsql -f)" % fn)
            print("== loading perf_test1 (COPY FROM STDIN) ==")
            nperf = load_perf_test1(cur)
            try:
                conn.commit()
            except Exception:
                pass
            print("  loaded %-55s (%d rows via COPY)" % (PERF_TABLE, nperf))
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
