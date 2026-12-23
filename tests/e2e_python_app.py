#!/usr/bin/env python3
"""Live end-to-end test of the python (application migration) job.

The Java scripts only diff the converted text. This converts a Vertica application
script (``fixtures/python_e2e/app_sample.py``) with the shipped rules through the real
entrypoint, RUNS the converted script against the target, and checks the resulting
tables.

It works in its own schema, ``v2s_py_e2e``: created here (the run stops if it already
exists) and dropped at the end. The target needs ``timestampdiff_ss``. The customers'
``hdPythonFunctions`` library is not part of this repo; a minimal stand-in is written to
the work folder.

NOT collected by pytest. Run with the same ``V2S_DST_*`` variables as ``e2e_m11.py``::

    python3 tests/e2e_python_app.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

import psycopg2

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(_HERE), "src"))

from vertica2synxdb import __main__ as entry  # noqa: E402

_CONFIG = os.path.join(_HERE, "fixtures", "java_e2e", "config")
_SAMPLE = os.path.join(_HERE, "fixtures", "python_e2e", "app_sample.py")
_SCHEMA = "v2s_py_e2e"
_DATE = "20260131"

_LIBRARY = '''
import os, sys, traceback
import psycopg2

def hdPama(dicts, dates):
    dicts["ARG_OPTIME"] = dates

def hdStart(name, dates):
    pass

hdEnd = hdStart

def gethdConn(name, dsn, conn, dates, position):
    conn = psycopg2.connect(
        host=os.environ["V2S_DST_HOST"], port=os.environ.get("V2S_DST_PORT", "5432"),
        user=os.environ.get("V2S_DST_USER", "gpadmin"), dbname=os.environ["V2S_DST_DB"],
        password=os.environ["V2S_DST_PWD"])
    conn.autocommit = True
    return conn

def hdQueryExe(sql, name, conn, dates, position):
    cur = conn.cursor()
    cur.execute(sql)
    return cur.fetchone()

def hdExe(sqls, name, conn, dates, position):
    for sql in sqls:
        conn.cursor().execute(sql)

def hdExcept(name, dates, position, error):
    print("FAILED at [%s]: %s" % (position, error))
    traceback.print_exc()
    sys.exit(1)
'''


def connect_target():
    return psycopg2.connect(
        host=os.environ["V2S_DST_HOST"], port=os.environ.get("V2S_DST_PORT", "5432"),
        user=os.environ.get("V2S_DST_USER", "gpadmin"), dbname=os.environ["V2S_DST_DB"],
        password=os.environ["V2S_DST_PWD"])


def convert(work, sample=_SAMPLE, extra=()):
    """Run the python job through the entrypoint; returns the converted script path.
    ``extra`` holds further command line options."""
    cfg_dir = os.path.join(work, "config")
    os.makedirs(cfg_dir)
    for name in ("v2h.json", "columns_list_inhouse.txt"):
        shutil.copy(os.path.join(_CONFIG, name), cfg_dir)
    with open(os.path.join(_CONFIG, "v2h-1.0.0.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    lib = os.path.join(work, "lib", "hdPythonFunctions.py")
    os.makedirs(os.path.dirname(lib))
    with open(lib, "w", encoding="utf-8") as f:
        f.write(_LIBRARY)
    cfg.update({"use-metadb": "false", "folder-root": work + "/", "folder-subdir": "",
                "schema-table-name-map-config-file": "", "python-lib-filepath": lib,
                "tablespace-name-optional": "true", "manual-python-dir": ""})
    # SynxDB4: default tablespace, no schema mapping.
    cfg["target-warehouse-map"] = {"target": {
        "dest-host": "unused", "dest-port": "5432", "dest-db": "unused", "dest-user": "unused",
        "dest-pwd": "", "DSN-name": "SynxDB4", "schema-name": "",
        "do-schema-map-in-script": "false"}}
    cfg["source-warehouse-map"] = {"source": {
        "source-host": "unused", "source-port": "5433", "source-db": "unused",
        "source-user": "unused", "source-pwd": ""}}
    config = os.path.join(cfg_dir, "config.json")
    with open(config, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)
    os.makedirs(os.path.join(work, "in"))
    shutil.copy(sample, os.path.join(work, "in"))
    rc = entry.main(["--config", config, "--job-type", "python",
                     "--input-folder-python", "in", "--output-folder-python", "out",
                     "--source-warehouse", "source", "--target-warehouse", "target", *extra])
    assert rc == 0, "conversion failed, rc=%s" % rc
    found = [os.path.join(d, n) for d, _s, names in os.walk(work) for n in names
             if n == os.path.basename(sample) and os.path.basename(d) == "out"]
    assert len(found) == 1, "converted script not found: %s" % found
    return found[0]


def _check(cur):
    """Compare the tables the script built; returns the number of mismatches."""
    failures = 0

    def expect(what, sql, want):
        nonlocal failures
        cur.execute(sql)
        got = cur.fetchall()
        failures += got != want
        print("  %-34s %s" % (what, "PASS" if got == want else "FAIL got %s want %s" % (got, want)))

    rows = [(1, 10), (2, None), (3, 5)]
    for table in ("t_upper", "t_paren", "t_with", "t_hint"):
        expect(table + " rows", "select id, amount from %s.%s order by id" % (_SCHEMA, table), rows)
        expect(table + " compressed", "select 'compresstype=zstd' = any(reloptions) from pg_class "
               "where oid = '%s.%s'::regclass" % (_SCHEMA, table), [(True,)])
    expect("t_cols types and collation",
           "select attname::text, format_type(atttypid, atttypmod), collname::text "
           "from pg_attribute a left join pg_collation c on c.oid = attcollation "
           "where attrelid = '%s.t_cols'::regclass and attnum > 0 order by attnum" % _SCHEMA,
           [("tag", "character varying(60)", "C"), ("code", "character(3)", "C"),
            ("n", "bigint", None)])
    expect("t_cols sorted as in Vertica", "select tag from %s.t_cols order by tag" % _SCHEMA,
           [("B",), ("b",)])
    # 23:59:50 -> 00:00:10 across a month end: every unit but the second crosses once.
    expect("functions", "select * from %s.result order by id" % _SCHEMA, [
        (1, 10, 10, 1, 1, 1, 1, 20, 1, 1),
        (2, 0, -1, 0, 0, 0, 0, 0, 0, 1)])
    return failures


def main():
    work = tempfile.mkdtemp(prefix="v2s_py_e2e_", dir=os.environ.get("V2S_E2E_WORKDIR"))
    script = convert(work)
    print("converted script:", script)
    conn = connect_target()
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("create schema " + _SCHEMA)  # fails if it exists: not ours to drop
    try:
        cur.execute(
            "create table {0}.src (statis_date varchar(8), id bigint, amount bigint, "
            "t1 timestamp, t2 timestamp) distributed by (id); "
            "insert into {0}.src values "
            "('{1}', 1, 10, '2026-01-31 23:59:50', '2026-02-01 00:00:10'), "
            "('{1}', 2, null, '2026-01-31 10:00:00', '2026-01-31 10:00:00'), "
            "('20260130', 3, 5, null, null)".format(_SCHEMA, _DATE))
        done = subprocess.run([sys.executable, script, _DATE], cwd=os.path.dirname(script))
        print("converted script exit code:", done.returncode)
        failures = _check(cur) if done.returncode == 0 else 1
    finally:
        cur.execute("drop schema %s cascade" % _SCHEMA)
        conn.close()
    print("PASS" if not failures else "FAIL (%d)" % failures)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
