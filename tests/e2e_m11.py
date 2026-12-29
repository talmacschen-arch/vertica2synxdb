#!/usr/bin/env python3
"""M11 live end-to-end driver — port of the Java ``end_to_end_test`` harness.

This replaces the Java shell harness (``bin/run.sh`` + ``run_e2e_test.sh`` +
``test_scenario_scripts/*.sh``). Each Java scenario is a pipeline of
``run.sh --job-type model|data|compare ...`` invocations with exit-code checks;
here each such invocation is one in-process :func:`run_tool` call, so a scenario
is a sequence of ``run_tool`` calls whose codes we check exactly as the shell
``if [ $? != 0 ]`` did.

**Why in-process (not ``python -m vertica2synxdb`` subprocess):** the CLI has no
``--source-pwd``/``--dest-pwd`` option — warehouse-map reads ``source-pwd`` /
``dest-pwd`` from the config JSON. To keep passwords off disk (this repo is
PUBLIC), we reproduce :func:`vertica2synxdb.__main__.main`'s flow, but inject the
passwords into the ``JobContext`` *after* ``cli.process`` has parsed the config
(``cli.process`` only fills the context; it opens no DB connection — version
checks happen later inside ``run``). The generated config therefore carries a
BLANK password, and no secret is ever written to a file.

**Nothing here is hard-coded about the environment** (also because the repo is
public): every connection field — host, port, user, db, password — comes from
environment variables, exactly like ``tests/live_smoke_*.py``.

NOT collected by pytest (filename is ``e2e_*``, not ``test_*``). Run manually::

    V2S_SRC_HOST=... V2S_SRC_PORT=... V2S_SRC_USER=... V2S_SRC_DB=... \
    V2S_SRC_PWD='...' \
    V2S_DST_HOST=... V2S_DST_PORT=... V2S_DST_USER=... V2S_DST_DB=... \
    V2S_DST_PWD='...' \
    python3 tests/e2e_m11.py [scenario ...]

Exit code 0 = every scenario PASSED; non-zero = at least one FAILED.
"""

import contextlib
import functools
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(_HERE)

# gpfdist (the default data-migration way) is invoked by bare name "gpfdist", but
# it is not on PATH on the SynxDB box; prepend its bin dir, exactly like
# tests/live_smoke_m7b.py. Overridable via V2S_GPFDIST_BIN_DIR. (The target
# segments fetch over HTTP from this host's gpfdist, so this host must be
# reachable from the cluster — on the SynxDB coordinator host it is.)
_GPFDIST_BIN_DIR = os.environ.get("V2S_GPFDIST_BIN_DIR", "/usr/local/synxdb4/bin")
if os.path.isdir(_GPFDIST_BIN_DIR) and _GPFDIST_BIN_DIR not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _GPFDIST_BIN_DIR + ":" + os.environ.get("PATH", "")
# Make the package importable straight from a checkout (not -I; we need the
# user site-packages where vertica_python / psycopg2 live — see memory note).
sys.path.insert(0, os.path.join(_REPO, "src"))

from vertica2synxdb.context import JobContext          # noqa: E402
from vertica2synxdb import cli, sysdb, connection       # noqa: E402
from vertica2synxdb import __main__ as entry            # noqa: E402
from vertica2synxdb.utility import log_utility          # noqa: E402

# The committed Java e2e assets (verbatim mirror, passwords redacted).
_JAVA_E2E = os.path.join(_HERE, "fixtures", "java_e2e", "end_to_end_test")
_JAVA_CONFIG = os.path.join(_HERE, "fixtures", "java_e2e", "config")
_INIT = os.path.join(_JAVA_E2E, "testenv_init_script")
# The Java scenario scripts also hold small expression/where fixture files
# (data_split_col.txt, data_extra_where_cond_*.txt, …) that some data jobs read
# by absolute path; reference them in place.
_SCRIPTS = os.path.join(_JAVA_E2E, "test_scenario_scripts")

# A session-local scratch workspace (config + run folders). Overridable so the
# caller can point it at the sandbox scratchpad.
_WORK = os.environ.get("V2S_E2E_WORKDIR") or os.path.join("/tmp", "v2s_e2e_m11")


def _env(name, default=None, required=False):
    val = os.environ.get(name, default)
    if required and not val:
        sys.exit("missing required env var %s" % name)
    return val


def _env_bool(name, default):
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _dst_conn():
    """psycopg2 connection to the target, from the same V2S_DST_* env the harness
    uses. For scenarios that assert a target row count directly (the Java scripts
    did this with a hard-coded ``psql`` + ``diff`` against a ``.result.*row.expect``
    file; we assert the count instead — same intent, no host hard-coding)."""
    import psycopg2
    return psycopg2.connect(
        host=_env("V2S_DST_HOST", required=True),
        port=int(_env("V2S_DST_PORT", "5432")),
        dbname=_env("V2S_DST_DB", required=True),
        user=_env("V2S_DST_USER", "gpadmin"),
        password=_env("V2S_DST_PWD", required=True),
        connect_timeout=15,
    )


def assert_target_count(table, expected):
    """Return 0 if ``select count(*) from <table>`` on the target == expected,
    else 1 (and print). Mirrors the Java scripts' psql-count + diff-vs-expect."""
    conn = _dst_conn()
    try:
        cur = conn.cursor()
        cur.execute("select count(*) from %s" % table)
        got = cur.fetchone()[0]
    finally:
        conn.close()
    if got == expected:
        print("  -> assert target %s count=%d (want %d): result [pass]" % (table, got, expected))
        return 0
    print("  -> assert target %s count=%d (want %d): result [fail]" % (table, got, expected))
    return 1


def _dst_exec(sql):
    """Run a DDL/admin statement on the target (autocommit), e.g. the Java scripts'
    ``psql -c "drop schema … cascade"`` / ``alter table … add column …``."""
    conn = _dst_conn()
    try:
        conn.autocommit = True
        conn.cursor().execute(sql)
    finally:
        conn.close()


def _dst_scalar(sql, params=None):
    conn = _dst_conn()
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        return cur.fetchone()[0]
    finally:
        conn.close()


def assert_target_exists(table, want=True):
    """Assert a schema-qualified target table exists (or not)."""
    exists = _dst_scalar("select to_regclass(%s) is not null", (table,))
    ok = (exists == want)
    print("  -> assert target %s exists=%s (want %s): result [%s]"
          % (table, exists, want, "pass" if ok else "fail"))
    return 0 if ok else 1


def assert_target_amname(table, want):
    """Assert the target table's access method (heap = row, ao_column = column)."""
    am = _dst_scalar("""select am.amname from pg_class c
        left join pg_am am on am.oid = c.relam where c.oid = %s::regclass""", (table,))
    ok = (am == want)
    print("  -> assert target %s amname=%s (want %s): result [%s]"
          % (table, am, want, "pass" if ok else "fail"))
    return 0 if ok else 1


# --------------------------------------------------------------------------- #
# config generation                                                           #
# --------------------------------------------------------------------------- #
def build_config():
    """Create a scratch config dir from the Java ``v2h-current.json`` with the
    two self-test warehouses pointed at the live env (password BLANK — injected
    in-process later). Returns the path of the generated config file.

    Decisions locked for M11 (see PORTING_PLAN / memory):
      * schema **pass-through** (``do-schema-map-in-script=false``) — source
        schema names built verbatim on the target, no mapping csv needed;
      * **no tablespace** (drop ``tablespace-name``) — MPP target, default;
      * ``use-metadb=false`` (already so in the Java config);
      * schema-table-name-map file cleared (only the python job would load it).
    """
    cfg_dir = os.path.join(_WORK, "config")
    if os.path.isdir(cfg_dir):
        shutil.rmtree(cfg_dir)
    os.makedirs(cfg_dir)

    # The general-config + column-datatype files are referenced by RELATIVE name
    # and resolved against the config file's own directory, so copy them next to
    # the generated config. (The big schema-map csvs are NOT needed for
    # model/data/compare under pass-through, so they are not copied.)
    shutil.copy(os.path.join(_JAVA_CONFIG, "columns_list_inhouse.txt"),
                os.path.join(cfg_dir, "columns_list_inhouse.txt"))
    # Copy the general config (conversion rules), but strip the opengauss/
    # Enterprise JDBC connection property preferQueryMode=simple from
    # dest-properties: connection.py turns it into the psycopg2 libpq option
    # "-c preferQueryMode=simple", which Cloudberry/PG14 rejects
    # ("unrecognized configuration parameter"). MPP target needs none of it.
    with open(os.path.join(_JAVA_CONFIG, "v2h.json"), encoding="utf-8") as f:
        gcfg = json.load(f)
    gcfg["dest-properties"] = []
    with open(os.path.join(cfg_dir, "v2h.json"), "w", encoding="utf-8") as f:
        json.dump(gcfg, f, ensure_ascii=False, indent=2)

    # v2h-current.json is a symlink to v2h-1.0.0.json — load the real file.
    base_path = os.path.realpath(os.path.join(_JAVA_CONFIG, "v2h-current.json"))
    with open(base_path, encoding="utf-8") as f:
        cfg = json.load(f)

    work_root = os.path.join(_WORK, "run")
    os.makedirs(work_root, exist_ok=True)

    cfg["use-metadb"] = "false"
    cfg["password-encrypted"] = "false"
    # MPP target (SynxDB4) does not use tablespaces; the Java default
    # of "false" (Enterprise 存算分离, requires dfs_tablespace) would force a
    # tablespace-name for model/python jobs. Make it optional here.
    cfg["tablespace-name-optional"] = "true"
    cfg["folder-root"] = work_root + "/"
    cfg["folder-subdir"] = ""
    cfg["schema-table-name-map-config-file"] = ""

    _src_conn_fields = {
        "source-host": _env("V2S_SRC_HOST", required=True),
        "source-port": _env("V2S_SRC_PORT", "5433"),
        "source-user": _env("V2S_SRC_USER", "dbadmin"),
        "source-pwd": "",                                   # injected in-process
        "source-db": _env("V2S_SRC_DB", required=True),
    }
    cfg["source-warehouse-map"] = {
        "self_test_source": dict(_src_conn_fields),
        # M11d — the HDFS data way configured in the config file (not on the command
        # line). The Java test_data_split_hdfs.sh "not command line, in config file"
        # step drives the hdfs way through a warehouse that carries the hdfs-* fields;
        # mirror it with the live cluster (see _hdfs_* helpers). The datalake_fdw
        # read-in fields (rpc port, auth, read-user) are JobContext defaults already
        # correct for this env (live_smoke_m7c_hdfs.py), so only these are needed.
        "self_test_source_with_hdfs": dict(_src_conn_fields, **{
            "data-migration-way": "hdfs",
            "hdfs-cluster-name": _hdfs_cluster_label(),
            "hdfs-host": _hdfs_host(),
            "hdfs-port": _hdfs_webhdfs_port(),
            "hdfs-folder-root": _hdfs_folder_root(),
            "hdfs-folder-root-cluster-name": _hdfs_export_cluster(),
            "hdfs-tabledata-clean-action": "print",
            "hdfs-tabledata-clean-user": _hdfs_clean_user(),
        }),
    }
    # Shared target connection fields; the three warehouses below differ ONLY in
    # their schema-map knobs (all point at the same live db).
    _dst_conn_fields = {
        "dest-host": _env("V2S_DST_HOST", required=True),
        "dest-port": _env("V2S_DST_PORT", "5432"),
        "dest-db": _env("V2S_DST_DB", required=True),
        "dest-user": _env("V2S_DST_USER", "gpadmin"),
        "dest-pwd": "",                                      # injected in-process
        "dest-options": "",
        "folder-subdir": "",
    }
    cfg["target-warehouse-map"] = {
        # pass-through (M11c-1): target schema = source schema.
        "self_test_target": dict(_dst_conn_fields,
                                 **{"schema-name": "", "do-schema-map-in-script": "false"}),
        # M11c-1b mechanism A — single schema-name collapse: every source schema
        # (csapdws, …) is rewritten to csapXXX on the target (model/data/compare).
        "self_test_target_schema_name": dict(_dst_conn_fields,
                                             **{"schema-name": "csapXXX",
                                                "do-schema-map-in-script": "false"}),
        # M11c-1b mechanism A — per-schema JSON remap: schema-name empty, so the
        # job falls back to the root v2h.json "schema-map" list (xx1.->yy1.,
        # xx2.->yy2.). Mirrors the Java warehouse of the same name.
        "self_test_target_no_schema_map_to_account": dict(
            _dst_conn_fields, **{"schema-name": "", "do-schema-map-in-script": "false"}),
        # M11e-2 — collate"C" OFF via the config warehouse (not the CLI flag): same
        # pass-through target, do-add-collateC=false. cli.process reads do-add-collateC
        # from the target warehouse (a different wiring path than the CLI flag).
        "self_test_target_no_collateC": dict(
            _dst_conn_fields, **{"schema-name": "", "do-schema-map-in-script": "false",
                                 "do-add-collateC": "false"}),
    }

    out = os.path.join(cfg_dir, "v2h-current.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return out


# --------------------------------------------------------------------------- #
# HDFS way (M11d) env + helpers                                               #
# --------------------------------------------------------------------------- #
# The Java e2e hard-codes its HDFS cluster (192.168.192.233 / i-vubvtjyc, webhdfs
# port 50070, folder-root /tmp/hashdata). Nothing about the environment is
# hard-coded here (public repo): the live cluster comes from V2S_HDFS_* with the
# proven M7c round-trip defaults (10.14.3.201, webhdfs 9870 — see
# live_smoke_m7c_hdfs.py / PORTING_PLAN risk §5). The datalake_fdw read-in fields
# (rpc 9000, auth=simple, read-user=source user) are JobContext defaults already
# correct for this env, so the whole HDFS way is driven through CLI flags alone.
def _hdfs_host():
    return _env("V2S_HDFS_HOST", "10.14.3.201")


def _hdfs_webhdfs_port():
    return _env("V2S_HDFS_WEBHDFS_PORT", "9870")


def _hdfs_folder_root():
    return _env("V2S_HDFS_FOLDER_ROOT", "/test/v2s_e2e")


def _hdfs_clean_user():
    return _env("V2S_HDFS_CLEAN_USER", "dbadmin")


def _hdfs_cluster_label():
    # The logical --hdfs-cluster-name tag (Java used "paa_cluster"); carried through
    # the run but not resolved to a host on this env.
    return _env("V2S_HDFS_CLUSTER_NAME", "paa_cluster")


def _hdfs_export_cluster():
    """EXPORT URL cluster = host:webhdfs-http-port. REQUIRED on this env and passed
    on every HDFS step: the Java scripts left ``--hdfs-folder-root-cluster-name``
    empty and relied on Vertica's configured default namenode (``hdfs:///...``),
    which this CE source does not have (empty -> Curl "Couldn't resolve host")."""
    return _env("V2S_HDFS_EXPORT_CLUSTER", "%s:%s" % (_hdfs_host(), _hdfs_webhdfs_port()))


def _clean_hdfs():
    """Port of the Java ``clean_hdfs_testdata``: a recursive WebHDFS DELETE of the
    folder-root so a re-EXPORT to an existing split dir does not fail 'directory
    exists' (EXPORT TO PARQUET creates, it never overwrites). A missing path (404)
    is benign and ignored — same as the Java curl that ran unconditionally."""
    root = _hdfs_folder_root().lstrip("/")
    url = ("http://%s:%s/webhdfs/v1/%s?op=DELETE&recursive=true&user.name=%s"
           % (_hdfs_host(), _hdfs_webhdfs_port(), root, _hdfs_clean_user()))
    try:
        r = subprocess.run(["curl", "-s", "-S", "-X", "DELETE", url],
                           capture_output=True, text=True, timeout=30)
        msg = (r.stdout or r.stderr or "").strip().replace("\n", " ")
        print("  (clean hdfs /%s -> %s)" % (root, msg[:140]))
    except Exception as e:
        print("  (clean hdfs /%s warn: %s)" % (root, e))


def _hdfs_opts(clean_action):
    """The command-line HDFS flags for one data step (Java ``hdfs_options`` /
    ``hdfs_options_delete``), with the EXPORT cluster forced explicit for this env."""
    return ["--data-migration-way", "hdfs",
            "--hdfs-cluster-name", _hdfs_cluster_label(),
            "--hdfs-host", _hdfs_host(),
            "--hdfs-port", _hdfs_webhdfs_port(),
            "--hdfs-folder-root", _hdfs_folder_root(),
            "--hdfs-folder-root-cluster-name", _hdfs_export_cluster(),
            "--hdfs-tabledata-clean-action", clean_action,
            "--hdfs-tabledata-clean-user", _hdfs_clean_user()]


# --------------------------------------------------------------------------- #
# one tool invocation (= one Java `run.sh ...`)                               #
# --------------------------------------------------------------------------- #
_DATA_RUNS = []     # (argv, the parameters in effect) of every data job, for the matrix


def run_tool(argv):
    """Reproduce ``__main__.main`` for one invocation, injecting passwords from
    env after the config is parsed. Returns 0 (success) / 1 (failure), like the
    process exit code the Java shell checked with ``$?``."""
    print("\n$ vertica2synxdb " + " ".join(argv))
    ctx = JobContext()
    ctx.job_id = entry._make_job_id()

    cli.process(argv, ctx)

    # inject credentials AFTER parse (config holds a blank password on purpose)
    ctx.source_pwd = _env("V2S_SRC_PWD", required=True)
    ctx.dest_pwd = _env("V2S_DST_PWD", required=True)

    # select-vsql uses the vsql CLI, whose -C (load-balancing) default redirects
    # to an unreachable backend when V25 is reached via a K8s LB (see
    # live_smoke_m7c.py / context note). Default it OFF here so select-vsql
    # scenarios connect; override with V2S_VSQL_LOAD_BALANCE=1. (Java hardcodes -C.)
    ctx.vsql_load_balance = _env_bool("V2S_VSQL_LOAD_BALANCE", False)
    # The single-node CE source (k=0) emits a benign "WARNING 6046 ... 0-safe" on
    # every connect; vsql prints it to stderr and the start-detection (Java-
    # faithful: tolerates only "license") would call it a failure. Tolerate it
    # here. Override/clear with V2S_VSQL_BENIGN_STDERR (comma-separated).
    ctx.vsql_benign_stderr_markers = [
        m for m in _env("V2S_VSQL_BENIGN_STDERR", "0-safe").split(",") if m]

    if ctx.job_type == "data":
        _DATA_RUNS.append((argv, {
            "data-migration-way": ctx.get_data_migration_way(),
            "load-with-copy-from": ctx.is_load_with_copy_from(),
            "extable-create-encoding": ctx.get_extable_create_encoding(),
            "do-replace-0x00": ctx.is_do_replace_0x00(),
            "do-replace-0x01": ctx.is_do_replace_0x01(),
            "use-separate-gpfdist": ctx.is_use_separate_gpfdist()}))

    log_opened = False
    try:
        if ctx.log_folder:
            log_utility.init(ctx.get_log_folder(), ctx.get_job_logs_dir(),
                             ctx.job_id, ctx.print_log_to_console)
            log_opened = True
            # Create the model/data/python/testdata/gpfdist IO folders, exactly
            # as the real entrypoint does (Java LogUtility.init). The gpfdist log
            # dir in particular must exist before a data job starts gpfdist.
            entry.init_io_folders(ctx)
        sysdb.init(ctx)                      # no-op when use_meta_db is False
        result = entry.run(ctx)
    except Exception:
        import traceback
        traceback.print_exc()
        result = False
    finally:
        if log_opened:
            log_utility.close()
        try:
            connection.close_all_connection()
        except Exception:
            pass
    return 0 if result else 1


def _pipeline(config, steps):
    """Run a model/data/compare pipeline; stop at the first non-zero rc, exactly
    like the Java scenario scripts (``if [ $? != 0 ]; then exit``)."""
    for label, extra in steps:
        argv = ["--config", config] + extra + [
            "--source-warehouse", "self_test_source",
            "--target-warehouse", "self_test_target",
        ]
        rc = run_tool(argv)
        if rc != 0:
            print("  -> %s: result [fail] (rc=%d)" % (label, rc))
            return rc
        print("  -> %s: result [pass]" % label)
    return 0


def _run_expect(config, label, extra, expect_pass):
    """Run one tool invocation (source=self_test_source, target=self_test_target)
    and check its exit code against the EXPECTED outcome. Unlike :func:`_pipeline`
    (every step must pass), the dirty scenarios have negative-path steps — the Java
    script's ``if [ $? -eq 0 ]; then exit`` — a load that MUST fail. Returns 0 when
    the observed outcome matches ``expect_pass``, else 1."""
    argv = ["--config", config] + extra + [
        "--source-warehouse", "self_test_source",
        "--target-warehouse", "self_test_target",
    ]
    rc = run_tool(argv)
    ok = (rc == 0) if expect_pass else (rc != 0)
    print("  -> %s: rc=%d want=%s result [%s]"
          % (label, rc, "pass" if expect_pass else "fail", "pass" if ok else "fail"))
    return 0 if ok else 1


def _run_capture(config, extra, target_wh):
    """Run one tool invocation and capture its stdout+stderr — the counterpart of
    the Java scripts' ``run.sh … > temp1.out 2>&1``. Lets a scenario assert on the
    SQL the tool *emits* (e.g. the partition-clean ``add_partition`` /
    ``drop_partition`` / ``delete`` / ``truncate partition`` statements demo_3
    greps for). Returns ``(rc, captured_text)``."""
    argv = ["--config", config] + extra + [
        "--source-warehouse", "self_test_source",
        "--target-warehouse", target_wh,
    ]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = run_tool(argv)
    text = buf.getvalue()
    print(text, end="")                 # still surface the log to the real console
    return rc, text


def _check_message(out, expect=(), unexpect=()):
    """Port of demo_3's ``check_message``: every ``expect`` substring must appear in
    the captured output and every ``unexpect`` substring must be absent. Returns 0
    on match, else 1 (and prints which assertion failed)."""
    for e in expect:
        if e not in out:
            print("  -> expect message MISSING [%s]: result [fail]" % e)
            return 1
    for u in unexpect:
        if u in out:
            print("  -> unexpected message FOUND [%s]: result [fail]" % u)
            return 1
    print("  -> message check (%d expect / %d unexpect): result [pass]"
          % (len(expect), len(unexpect)))
    return 0


# --------------------------------------------------------------------------- #
# scenarios                                                                    #
# --------------------------------------------------------------------------- #
def scenario_empty_table(config):
    """Port of ``test_scenario_scripts/test_empty_table.sh`` (first half only;
    the second half exercises the ``dfs_tablespace`` workaround, N/A on our MPP
    target). model -> data -> compare over the empty partitioned table."""
    t = "csapdws.empty_table"
    return _pipeline(config, [
        ("model", ["--job-type", "model",
                   "--create-schema-if-not-exist", "true",
                   "--drop-before-create", "true",
                   "--include-table", t]),
        ("data", ["--job-type", "data",
                  "--include-table", t,
                  "--stat-column", "statis_date",
                  "--stat-column-value", "20230920"]),
        ("compare", ["--job-type", "compare",
                     "--include-table", t,
                     "--stat-column", "statis_date",
                     "--stat-column-value", "20230920"]),
    ])


def scenario_commu_day(config):
    """M11b acceptance anchor: model -> data -> compare over a REAL-DATA
    partitioned table (``csapdws.tb_dws_ct_vona_commu_day``, seeded by
    ``tests/e2e_init_source.py``; 5 partitions x 100 rows). Unlike empty_table
    this exercises a non-trivial compare (sum/length/count over real rows),
    which is what empty_table could not. Migrates one partition (statis_date
    20230920 = 100 rows)."""
    t = "csapdws.tb_dws_ct_vona_commu_day"
    v = "20230920"
    return _pipeline(config, [
        ("model", ["--job-type", "model",
                   "--create-schema-if-not-exist", "true",
                   "--drop-before-create", "true",
                   "--include-table", t]),
        ("data", ["--job-type", "data",
                  "--include-table", t,
                  "--stat-column", "statis_date",
                  "--stat-column-value", v]),
        ("compare", ["--job-type", "compare",
                     "--include-table", t,
                     "--stat-column", "statis_date",
                     "--stat-column-value", v]),
    ])


# --------------------------------------------------------------------------- #
# M11c-1: the non-HDFS pipeline family (pass-through target, decision A)        #
#                                                                               #
# All target tables are built pass-through (target schema = source schema), as #
# locked for M11 — the Java scripts' `csapXXX`/`yy1` targets come from the Java #
# warehouse's schema-MAP (do-schema-map-in-script=true, schema-name=csapXXX),   #
# which our self_test_target does NOT do (schema-name=""). The schema-MAP        #
# feature itself (the `normal schema map xx1->yy1` sections) is deferred to a   #
# follow-up (c-1b) that adds a mapped warehouse. Where a Java script asserted a #
# target state with psql + diff-vs-`.result.*row.expect`, we assert the count   #
# via assert_target_count (same intent, no host hard-coding).                   #
# --------------------------------------------------------------------------- #
_ANCHOR = "csapdws.tb_dws_ct_vona_commu_day"


def _mdc_steps(table, value, model_extra=(), data_extra=(), compare_extra=()):
    """One model -> data -> compare triple (the unit every pipeline script repeats)."""
    stat = (["--stat-column", "statis_date", "--stat-column-value", value]
            if value else [])
    return [
        ("model", ["--job-type", "model", "--create-schema-if-not-exist", "true",
                   "--drop-before-create", "true", "--include-table", table,
                   *model_extra]),
        ("data", ["--job-type", "data", "--include-table", table, *stat, *data_extra]),
        ("compare", ["--job-type", "compare", "--include-table", table, *stat,
                     *compare_extra]),
    ]


def scenario_pipeline(config):
    """Port of ``test_pipeline_model_data_compare.sh`` pass-through sections:
    the same partition (statis_date=20230920, 100 rows) migrated with four target
    DDL variants — default (hash on statis_date), NO_PARTITION_COLUMN, DISTRIBUTED
    REPLICATED, DISTRIBUTED RANDOMLY — each a full model->data->compare. (The
    `normal schema map xx1->yy1` section needs a mapped warehouse → c-1b.)"""
    steps = []
    steps += _mdc_steps(_ANCHOR, "20230920")                                           # default
    steps += _mdc_steps(_ANCHOR, "20230920",
                        model_extra=["--table-partition-column", "no_partition_column"])
    steps += _mdc_steps(_ANCHOR, "20230920",
                        model_extra=["--table-distribution-column", "DISTRIBUTED_REPLICATED"])
    steps += _mdc_steps(_ANCHOR, "20230920",
                        model_extra=["--table-distribution-column", "DISTRIBUTED_RANDOMLY"])
    return _pipeline(config, steps)


def scenario_pipeline_orientation(config):
    """The ``--orientation column`` (column-oriented target) variants, crossed with
    the distribution options — the column-store model DDL path."""
    steps = []
    steps += _mdc_steps(_ANCHOR, "20230920", model_extra=["--orientation", "column"])
    steps += _mdc_steps(_ANCHOR, "20230920",
                        model_extra=["--table-partition-column", "no_partition_column",
                                     "--orientation", "column"])
    steps += _mdc_steps(_ANCHOR, "20230920",
                        model_extra=["--table-distribution-column", "DISTRIBUTED_REPLICATED",
                                     "--orientation", "column"])
    steps += _mdc_steps(_ANCHOR, "20230920",
                        model_extra=["--table-distribution-column", "DISTRIBUTED_RANDOMLY",
                                     "--orientation", "column"])
    return _pipeline(config, steps)


def scenario_pipeline_vsql(config):
    """Port of ``test_pipeline_model_data_compare_2.sh``: same as the default
    pipeline but the data step uses ``--data-migration-way select-vsql`` (the vsql
    read path instead of gpfdist)."""
    return _pipeline(config, _mdc_steps(
        _ANCHOR, "20230920",
        data_extra=["--data-migration-way", "select-vsql"]))


def scenario_multiple_period(config):
    """Port of ``test_pipeline_model_data_compare_multiple_period.sh``: one model,
    then data+compare over a MULTI-period stat value (comma list + a range),
    then a per-period compare for each of the five partitions."""
    multi = "20230920,20230929-20231102"
    steps = _mdc_steps(_ANCHOR, multi)
    for v in ("20230929", "20230930", "20231101", "20231102"):
        steps.append(("compare %s" % v,
                      ["--job-type", "compare", "--include-table", _ANCHOR,
                       "--stat-column", "statis_date", "--stat-column-value", v]))
    return _pipeline(config, steps)


def scenario_multi_table(config):
    """Port of ``test_pipeline_model_data_compare_multiple_period_multi_table.sh``:
    two tables (anchor + its select-into copy ``_2``) migrated together in one
    model/data/compare, multi-period value, ``--compare-lastN 5``."""
    t2 = "csapdws.tb_dws_ct_vona_commu_day_2"
    tables = "%s,%s" % (_ANCHOR, t2)
    value = "20231101,20230929-20230930,20231102"
    stat = ["--stat-column", "statis_date", "--stat-column-value", value]
    return _pipeline(config, [
        ("model", ["--job-type", "model", "--create-schema-if-not-exist", "true",
                   "--drop-before-create", "true", "--include-table", tables]),
        ("data", ["--job-type", "data", "--include-table", tables, *stat]),
        ("compare", ["--job-type", "compare", "--include-table", tables, *stat,
                     "--compare-lastN", "5"]),
    ])


def scenario_dup_dist_col(config):
    """Port of ``test_pipeline_model_data_compare_dup_dist_col_table.sh``:
    model/data/compare over ``tb_dws_ct_vona_commu_day2_dup_dist_col`` (a variant
    whose distribution column is duplicated) — exercises the dup-dist-col MODEL DDL
    path (the table carries no seed, so data/compare run over 0 rows)."""
    t = "csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col"
    return _pipeline(config, _mdc_steps(t, "20230920"))


def scenario_pk_uk(config):
    """Port of ``test_pipeline_model_data_compare_pk_uk_table.sh``: model/data/
    compare for t_pk and t_uk (9 rows each), then the delete+reload target-count
    checks (Java psql+diff vs .0row/.9row.expect → assert_target_count)."""
    for t in ("csapdws.t_pk", "csapdws.t_uk"):
        rc = _pipeline(config, _mdc_steps(t, value=None))     # whole table (no stat col)
        if rc != 0:
            return rc
    # delete the target then migrate the c1=100 slice (no such row) -> 0 rows
    tgt = "csapdws.t_pk"
    conn = _dst_conn()
    try:
        conn.cursor().execute("delete from %s" % tgt)
        conn.commit()
    finally:
        conn.close()
    rc = _pipeline(config, [("data", ["--job-type", "data", "--include-table", "csapdws.t_pk",
                                      "--stat-column", "c1", "--stat-column-value", "100"])])
    if rc != 0:
        return rc
    rc = assert_target_count(tgt, 0)
    if rc != 0:
        return rc
    # delete again, migrate with --try-get-data-anyway true -> full 9 rows
    conn = _dst_conn()
    try:
        conn.cursor().execute("delete from %s" % tgt)
        conn.commit()
    finally:
        conn.close()
    rc = _pipeline(config, [("data", ["--job-type", "data", "--include-table", "csapdws.t_pk",
                                      "--stat-column", "c1", "--stat-column-value", "100",
                                      "--try-get-data-anyway", "true"])])
    if rc != 0:
        return rc
    return assert_target_count(tgt, 9)


def scenario_diff_target_table_name(config):
    """Port of ``test_pipeline_model_data_compare_diff_target_table_name.sh``:
    migrate the anchor into a DIFFERENTLY named target table via ``--target-table``;
    assert the renamed table exists with 0 rows after model and 100 after data
    (proves ``--target-table`` takes effect)."""
    tgt_name = "tb_dws_new_ct_vona_commu_day_abc"
    tgt_full = "csapdws.%s" % tgt_name       # pass-through: target schema = source schema
    rc = run_tool(["--config", config, "--job-type", "model",
                   "--create-schema-if-not-exist", "true", "--drop-before-create", "true",
                   "--include-table", _ANCHOR, "--target-table", tgt_name,
                   "--source-warehouse", "self_test_source",
                   "--target-warehouse", "self_test_target"])
    if rc != 0:
        return rc
    if assert_target_count(tgt_full, 0) != 0:
        return 1
    rc = run_tool(["--config", config, "--job-type", "data", "--include-table", _ANCHOR,
                   "--target-table", tgt_name, "--stat-column", "statis_date",
                   "--stat-column-value", "20230920",
                   "--source-warehouse", "self_test_source",
                   "--target-warehouse", "self_test_target"])
    if rc != 0:
        return rc
    return assert_target_count(tgt_full, 100)


# --------------------------------------------------------------------------- #
# M11c-1b — schema-MAP (mechanism A: model/data/compare target-schema remap)   #
# --------------------------------------------------------------------------- #
def _schema_map_mdc(config, source_table, value, target_warehouse, mapped_full, expected):
    """model -> data -> compare for ``source_table`` under a schema-remapping
    target warehouse, asserting the table lands in the REMAPPED schema
    (``mapped_full``, NOT the source schema): count 0 after model, ``expected``
    after data, and a passing compare (source vs the remapped target)."""
    rc = run_tool(["--config", config, "--job-type", "model",
                   "--create-schema-if-not-exist", "true", "--drop-before-create", "true",
                   "--include-table", source_table,
                   "--source-warehouse", "self_test_source",
                   "--target-warehouse", target_warehouse])
    if rc != 0:
        return rc
    if assert_target_count(mapped_full, 0) != 0:
        return 1
    rc = run_tool(["--config", config, "--job-type", "data", "--include-table", source_table,
                   "--stat-column", "statis_date", "--stat-column-value", value,
                   "--source-warehouse", "self_test_source",
                   "--target-warehouse", target_warehouse])
    if rc != 0:
        return rc
    if assert_target_count(mapped_full, expected) != 0:
        return 1
    return run_tool(["--config", config, "--job-type", "compare", "--include-table", source_table,
                     "--stat-column", "statis_date", "--stat-column-value", value,
                     "--source-warehouse", "self_test_source",
                     "--target-warehouse", target_warehouse])


def scenario_schema_name_map(config):
    """Port of the ``--target-warehouse self_test_target`` (schema-name=csapXXX)
    section of test_pipeline_model_data_compare.sh: every source schema collapses
    to csapXXX. Migrate the real-data anchor csapdws.tb_dws_ct_vona_commu_day
    (100 rows @ 20230920) -> csapXXX.tb_dws_ct_vona_commu_day."""
    return _schema_map_mdc(config, _ANCHOR, "20230920",
                           "self_test_target_schema_name",
                           "csapXXX.tb_dws_ct_vona_commu_day", 100)


def scenario_schema_map_json(config):
    """Port of the ``--target-warehouse self_test_target_no_schema_map_to_account``
    section: schema-name empty -> root v2h.json schema-map JSON xx1.->yy1.
    Migrate xx1.tb_dws_ct_vona_commu_day (100 rows @ 20230920) -> yy1.*."""
    return _schema_map_mdc(config, "xx1.tb_dws_ct_vona_commu_day", "20230920",
                           "self_test_target_no_schema_map_to_account",
                           "yy1.tb_dws_ct_vona_commu_day", 100)


_C1B = ["schema_name_map", "schema_map_json"]


def scenario_c1b(config):
    """Run the whole M11c-1b group; fail if any sub-scenario fails."""
    bad = 0
    for name in _C1B:
        print("\n---- c1b sub-scenario [%s] ----" % name)
        if SCENARIOS[name](config) != 0:
            print("  ==> [%s] FAIL" % name)
            bad = 1
    return bad


# --------------------------------------------------------------------------- #
# M11c-2 — data-path flag variants (batch size / separator / extra-where /     #
# data split): model once, then N data+compare runs with varying data flags.   #
# --------------------------------------------------------------------------- #
_T_SPLIT = "csapdws.t_datasplit"
# The wide (52-col) COPY-loaded big-dataset table, built by
# tests/e2e_init_source.py::load_perf_test1 (V2S_PERF_ROWS rows, default 2000).
_T_PERF = "public.perf_test1"


def _model_once_then_runs(config, table, runs, model_extra=()):
    """model (drop-before-create true) once for ``table``, then for each
    ``(value, data_extra, compare_extra)`` run a data + compare pair, checking
    rc==0 at every step. Re-running data is idempotent because delete-before-load
    defaults true — the stat-column-value rows are cleared before each reload."""
    rc = run_tool(["--config", config, "--job-type", "model",
                   "--create-schema-if-not-exist", "true", "--drop-before-create", "true",
                   "--include-table", table, "--source-warehouse", "self_test_source",
                   "--target-warehouse", "self_test_target", *model_extra])
    if rc != 0:
        return rc
    for value, data_extra, compare_extra in runs:
        rc = run_tool(["--config", config, "--job-type", "data", "--include-table", table,
                       "--stat-column", "statis_date", "--stat-column-value", value,
                       "--source-warehouse", "self_test_source",
                       "--target-warehouse", "self_test_target", *data_extra])
        if rc != 0:
            return rc
        rc = run_tool(["--config", config, "--job-type", "compare", "--include-table", table,
                       "--stat-column", "statis_date", "--stat-column-value", value,
                       "--source-warehouse", "self_test_source",
                       "--target-warehouse", "self_test_target", *compare_extra])
        if rc != 0:
            return rc
    return 0


def scenario_data_batch_size(config):
    """Port of test_data_diff_batch_size.sh: anchor @20230920 loaded with varying
    --read-rowcount / --load-batchcount; every data+compare must pass."""
    runs = [("20230920", [], [])]
    for r, b in [("10", "1000"), ("10", "3"), ("30", "1000"), ("30", "2")]:
        bf = ["--read-rowcount", r, "--load-batchcount", b]
        runs.append(("20230920", bf, bf))
    return _model_once_then_runs(config, _ANCHOR, runs)


def scenario_data_separator(config):
    """Port of test_data_diff_separator.sh: default separator, then
    --column-value-separator '='. (The multi-char use_mc block is dead code in
    the Java asset — inside a COMMENT heredoc — so it is not ported.)"""
    runs = [("20230920", [], []),
            ("20230920", ["--column-value-separator", "="], [])]
    return _model_once_then_runs(config, _ANCHOR, runs)


def scenario_data_extra_where(config):
    """Port of test_data_extra_where_cond.sh on csapdws.t_datasplit: load+compare
    with a --data-where-extra-expression-file applied to BOTH data and compare
    (so the two sides filter identically). file1=`c4= 100` @20231122,
    file2=`c3 = 'abc'` @20231123."""
    f1 = os.path.join(_SCRIPTS, "data_extra_where_cond_1.txt")
    f2 = os.path.join(_SCRIPTS, "data_extra_where_cond_2.txt")
    runs = [("20231122", ["--data-where-extra-expression-file", f1],
                         ["--data-where-extra-expression-file", f1]),
            ("20231123", ["--data-where-extra-expression-file", f2],
                         ["--data-where-extra-expression-file", f2])]
    return _model_once_then_runs(config, _T_SPLIT, runs)


def scenario_data_split(config):
    """Port of test_data_split.sh on csapdws.t_datasplit: exercise the data-split
    paths — --data-split-column-expression-file and --data-split-column
    single/multi — plus plain (unsplit) runs, over single and range
    (20231122-20231123) periods. (test_data_split_new.sh is byte-identical;
    test_data_split_2.sh only adds select-vsql, already covered in c-1.)"""
    exp = os.path.join(_SCRIPTS, "data_split_col_exp.txt")
    col = os.path.join(_SCRIPTS, "data_split_col.txt")
    runs = [
        ("20231122", ["--data-split-column-expression-file", exp], []),
        ("20231122", ["--data-split-column-expression-file", col], []),
        ("20231122-20231123", ["--data-split-column", "c3,c4"], []),
        ("20231122", ["--data-split-column", "c3,c4"], []),
        ("20231122-20231123", ["--data-split-column", "c4"], []),
        ("20231122", ["--data-split-column", "c4"], []),
        ("20231122", ["--data-split-column", "c3,c4"], []),
        ("20231122", ["--data-split-column", "c3"], []),
        ("20231122", [], []),
        ("20231122-20231123", [], []),
    ]
    return _model_once_then_runs(config, _T_SPLIT, runs)


@contextlib.contextmanager
def _own_gpfdist(serve_dir, log):
    """A gpfdist that the tool did not start, serving ``serve_dir``. Yields (process, port)."""
    with socket.socket() as s:                   # the tool itself uses 20000-20100
        s.bind(("", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(["gpfdist", "-d", serve_dir, "-p", str(port), "-l", log],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            if proc.poll() is not None:
                raise RuntimeError("gpfdist did not start, see %s" % log)
            time.sleep(0.1)
        else:
            raise RuntimeError("gpfdist does not listen on port %d" % port)
        yield proc, port
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def scenario_separate_gpfdist(config):
    """Port of cases 6_1 and 6_2 of run_e2e_data_test_diff_parameters.sh: the files go
    to the directory of a gpfdist that is already running, and the tool starts none.

    Beyond the Java cases: select-fetch, a data split (one external table per part), and
    both forms of the URL, with gpfdist serving the data directory itself or a parent of
    it (``separate-gpfdist-external-table-path``). Case 6_3 is 6_2 behind nginx; it only
    differs in the port and is not ported."""
    if _model(config, _T_SPLIT, "self_test_target", "--drop-before-create", "true") != 0:
        return 1

    root = os.path.join(_WORK, "separate_gpfdist")
    if os.path.isdir(root):
        shutil.rmtree(root)
    data_dir = os.path.join(root, "v2s_data")
    os.makedirs(data_dir)
    host = os.environ.get("VT2HD_CONTAINER_HOST_IP") or socket.gethostbyname(socket.gethostname())
    period = ["--include-table", _T_SPLIT, "--stat-column", "statis_date",
              "--stat-column-value", "20231122"]

    def check(label, cfg, port, url_path, way, extra=(), parts=1):
        print("\n-- separate gpfdist: %s" % label)
        rc, out = _run_capture(cfg, ["--job-type", "data", *period,
                                     "--data-migration-way", way, *extra], "self_test_target")
        # The table directory follows the served one; "//" as in the Java tool.
        prefix = "gpfdist://%s:%d/%s//%s/" % (host, port, url_path, _T_SPLIT)
        urls = {u for u in re.findall(r"gpfdist://[^']+", out) if u.startswith(prefix)}
        # The tool removes the files after loading them.
        left = [f for _, _, names in os.walk(data_dir) for f in names]
        ok = rc == 0 and len(urls) >= parts and not left
        print("  -> %s: rc=%d, locations=%d (want >= %d), files left=%d: result [%s]"
              % (label, rc, len(urls), parts, len(left), "pass" if ok else "fail"))
        if not ok or _check_message(out, [], ["start gpfdist with command"]) != 0:
            return 1
        return _run_expect(config, label + " compare", ["--job-type", "compare", *period], True)

    def flags(port, url_path=""):
        return ["--use-separate-gpfdist", "true", "--separate-gpfdist-datadir", data_dir,
                "--separate-gpfdist-host", host, "--separate-gpfdist-port", str(port),
                "--separate-gpfdist-external-table-path", url_path]

    with _own_gpfdist(root, os.path.join(root, "parent.log")) as (proc, port):
        # As in Java, from the config file. It must be next to the files it refers to.
        with open(config, encoding="utf-8") as f:
            cfg = json.load(f)
        cfg.update({"use-separate-gpfdist": "true", "separate-gpfdist-datadir": data_dir,
                    "separate-gpfdist-host": host, "separate-gpfdist-port": str(port),
                    "separate-gpfdist-external-table-path": "v2s_data"})
        separate_config = os.path.join(os.path.dirname(config), "v2h-separate-gpfdist.json")
        with open(separate_config, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)

        for way in ("select-together", "select-vsql", "select-fetch"):
            if check("config file, " + way, separate_config, port, "v2s_data", way) != 0:
                return 1
        if check("command line, data split", config, port, "v2s_data", "select-together",
                 flags(port, "v2s_data") + ["--data-split-column", "c3"], parts=2) != 0:
            return 1
        # A path gpfdist does not serve must fail the job, not load nothing.
        if _run_expect(config, "wrong external table path (-> must FAIL)",
                       ["--job-type", "data", *period, *flags(port, "no_such_dir")], False) != 0:
            return 1
        if proc.poll() is not None:
            print("  -> the separate gpfdist was stopped: result [fail]")
            return 1

    with _own_gpfdist(data_dir, os.path.join(root, "data.log")) as (proc, port):
        return check("command line, gpfdist serves the data dir", config, port, "",
                     "select-together", flags(port))


_C2 = ["data_batch_size", "data_separator", "data_extra_where", "data_split",
       "separate_gpfdist"]


def scenario_c2(config):
    """Run the whole M11c-2 group; fail if any sub-scenario fails."""
    bad = 0
    for name in _C2:
        print("\n---- c2 sub-scenario [%s] ----" % name)
        if SCENARIOS[name](config) != 0:
            print("  ==> [%s] FAIL" % name)
            bad = 1
    return bad


# --------------------------------------------------------------------------- #
# M11c-2b — model-only --drop-before-create semantics, --orientation column,    #
# and target-wider-than-source. Verified via catalog/behaviour (the Java        #
# \d-vs-expect diffs are Enterprise-targeted and won't byte-match SynxDB4).     #
# --------------------------------------------------------------------------- #
_DAY4 = "csaprp.tb_rp_ct_vona_busi_hand_succ_day4"
_DAY3 = "csaprp.tb_rp_ct_vona_busi_hand_succ_day3"
# vt2hd_ rename tables left in csaprp after the 2nd rename of the (statis_date-
# partitioned) day4 table. Baselined live on SynxDB4 = 3 (the renamed parent +
# its 2 native partition children _1_prt_p_20230920 / _20230921). Java's psql \d
# counted 5 on the old Enterprise target (different partition-child structure);
# the rename behaviour is correct — only the arch-specific child count differs.
_RENAME_COUNT = 3


def _model(config, table, target_wh, *extra):
    return run_tool(["--config", config, "--job-type", "model",
                     "--create-schema-if-not-exist", "true", "--include-table", table,
                     "--source-warehouse", "self_test_source",
                     "--target-warehouse", target_wh, *extra])


def _vt2hd_day4_count():
    return _dst_scalar("""select count(*) from pg_tables
        where schemaname='csaprp' and tablename like 'vt2hd%%'
          and tablename like '%%tb_rp_ct_v%%' and tablename like '%%day4%%'""")


def scenario_model_statis_date(config):
    """Port of test-model-STATIS_DATE.sh on csaprp.…day4 (pass-through target):
    verify --drop-before-create semantics behaviourally —
      1. drop-before-create true -> pass, table exists;
      2. default (no drop) on an EXISTING table -> MUST fail;
      3. drop-before-create true -> pass;
      4. drop schema; rename on a clean schema -> pass, NO vt2hd_ tables;
      5. rename again (table exists) -> pass, vt2hd_ rename tables present."""
    wh = "self_test_target_no_schema_map_to_account"   # schema-name empty -> csaprp passes through
    if _model(config, _DAY4, wh, "--drop-before-create", "true") != 0:
        return 1
    if assert_target_exists(_DAY4) != 0:
        return 1
    rc = _model(config, _DAY4, wh)                      # no drop, table exists -> must fail
    print("  -> model (no drop) on existing table rc=%d (want !=0): result [%s]"
          % (rc, "pass" if rc != 0 else "fail"))
    if rc == 0:
        return 1
    if _model(config, _DAY4, wh, "--drop-before-create", "true") != 0:
        return 1
    _dst_exec("drop schema if exists csaprp cascade")
    if _model(config, _DAY4, wh, "--drop-before-create", "rename") != 0:
        return 1
    n0 = _vt2hd_day4_count()
    print("  -> after rename on clean schema: vt2hd_*day4 count=%d (want 0)" % n0)
    if n0 != 0:
        return 1
    if _model(config, _DAY4, wh, "--drop-before-create", "rename") != 0:
        return 1
    n1 = _vt2hd_day4_count()
    print("  -> after 2nd rename: vt2hd_*day4 count=%d (want %d): result [%s]"
          % (n1, _RENAME_COUNT, "pass" if n1 == _RENAME_COUNT else "fail"))
    return 0 if n1 == _RENAME_COUNT else 1


def scenario_model_statis_month(config):
    """Port of test-model-statis_month.sh on csaprp.…day3 (statis_month-partitioned)
    -> csapXXX.…day3 (schema-name collapse). Row model then --orientation column;
    assert the target exists and its access method flips ao_row -> ao_column."""
    wh = "self_test_target_schema_name"               # schema-name=csapXXX
    tgt = "csapXXX.tb_rp_ct_vona_busi_hand_succ_day3"
    if _model(config, _DAY3, wh, "--drop-before-create", "true") != 0:
        return 1
    # SynxDB4 creates these migrated tables append-only ROW (ao_row) by default;
    # --orientation column flips them to append-only COLUMN (ao_column).
    if assert_target_exists(tgt) != 0 or assert_target_amname(tgt, "ao_row") != 0:
        return 1
    if _model(config, _DAY3, wh, "--drop-before-create", "true", "--orientation", "column") != 0:
        return 1
    return assert_target_amname(tgt, "ao_column")


def scenario_hd_has_more_cols(config):
    """Port of test_pipeline_model_data_compare_case_hd_has_more_cols_new.sh:
    migrate csapdws.t_datasplit, ALTER the TARGET to add 3 columns absent on the
    source, then re-migrate — proving a wider target still loads and compares.
    (The leading clean_hdfs curl is a stray HDFS cleanup, not a data job → dropped.)"""
    tgt = "csapdws.t_datasplit"                        # self_test_target is pass-through

    def data_then_compare():
        rc = run_tool(["--config", config, "--job-type", "data", "--include-table", _T_SPLIT,
                       "--stat-column", "statis_date", "--stat-column-value", "20231122",
                       "--source-warehouse", "self_test_source", "--target-warehouse", "self_test_target"])
        if rc != 0:
            return rc
        return run_tool(["--config", config, "--job-type", "compare", "--include-table", _T_SPLIT,
                         "--stat-column", "statis_date", "--stat-column-value", "20231122",
                         "--source-warehouse", "self_test_source", "--target-warehouse", "self_test_target"])

    if _model(config, _T_SPLIT, "self_test_target", "--drop-before-create", "true") != 0:
        return 1
    if data_then_compare() != 0:
        return 1
    _dst_exec("alter table %s add column c_xx_1 int, add column c_xx_2 timestamp, "
              "add column c_xx_3 varchar" % tgt)
    ncols = _dst_scalar("select count(*) from information_schema.columns "
                        "where table_schema='csapdws' and table_name='t_datasplit'")
    print("  -> after ALTER add 3 cols: target col count=%d (want 7): result [%s]"
          % (ncols, "pass" if ncols == 7 else "fail"))
    if ncols != 7:
        return 1
    return data_then_compare()


_C2B = ["model_statis_date", "model_statis_month", "hd_has_more_cols"]


def scenario_c2b(config):
    """Run the whole M11c-2b group; fail if any sub-scenario fails."""
    bad = 0
    for name in _C2B:
        print("\n---- c2b sub-scenario [%s] ----" % name)
        if SCENARIOS[name](config) != 0:
            print("  ==> [%s] FAIL" % name)
            bad = 1
    return bad


# --------------------------------------------------------------------------- #
# M11c-3 — boundary / dirty / partition. Needs the boundary+dirty source tables #
# built by tests/e2e_init_source.py (VSQL_FILES). c-3a landed the source loader  #
# + the all-positive boundary pipeline; c-3b adds the dirty negative-path        #
# scenarios below; the partition (demo_3) scenario follows in c-3c.             #
# --------------------------------------------------------------------------- #
_T_BOUNDARY = "csapdws.t_boundrary_data"


def scenario_data_boundary(config):
    """Port of test_data_boundary_data_2.sh (which, despite its name, drives
    csapdws.t_boundrary_data — the table full of boundary values: NULL, empty
    string, the COPY end-marker ``\\.``, ``\\N``, every shell special char, and an
    embedded newline). One all-positive pipeline: model -> data (gpfdist) ->
    compare, then the same data via select-vsql, then five extra compare shapes
    (row-count toggle, count-only, sum algorithm, specific-column c2, and
    specific-column c2 + sum). Every step must pass."""
    t = _T_BOUNDARY
    steps = [
        ("model", ["--job-type", "model", "--create-schema-if-not-exist", "true",
                   "--drop-before-create", "true", "--include-table", t]),
        ("data (gpfdist)", ["--job-type", "data", "--include-table", t]),
        ("compare", ["--job-type", "compare", "--include-table", t]),
        ("data (select-vsql)", ["--job-type", "data", "--data-migration-way",
                                "select-vsql", "--include-table", t]),
        ("compare", ["--job-type", "compare", "--include-table", t]),
        ("compare no-col-rowcount", ["--job-type", "compare", "--include-table", t,
            "--compare-do-total-row-count-if-count-a-column", "false"]),
        ("compare count", ["--job-type", "compare", "--include-table", t,
                           "--compare-type", "count"]),
        ("compare sum", ["--job-type", "compare", "--include-table", t,
                         "--compare-algorithm", "sum"]),
        ("compare specificColumn c2", ["--job-type", "compare", "--include-table", t,
            "--compare-type", "specificColumn", "--compare-column", "c2"]),
        ("compare specificColumn c2 sum", ["--job-type", "compare", "--include-table", t,
            "--compare-type", "specificColumn", "--compare-column", "c2",
            "--compare-algorithm", "sum"]),
    ]
    return _pipeline(config, steps)


_T_DIRTY = "public.tb_dirty_data"
_T_DIRTY2 = "public.tb_dirty_data_2"


def _dirty_model_step(t):
    return ("model", ["--job-type", "model", "--create-schema-if-not-exist", "true",
                      "--drop-before-create", "true", "--include-table", t], True)


def scenario_data_dirty(config):
    """Port of test_data_dirty.sh on public.tb_dirty_data (a row carries a raw
    0x01 byte — the DEFAULT column separator — plus a double-quote, which earlier
    versions mishandled). model, then the default data load MUST FAIL (0x01
    collides with the delimiter), then nine variants that all pass: a non-colliding
    separator (``x02`` / ``|``) over each of the three load ways (gpfdist /
    select-vsql / copy-from), and ``--do-replace-0x01`` (strips the 0x01) over the
    same three ways. Every passing load lands all 6 source rows.

    Baselines captured live on SynxDB4 4.5.5-rc.4 (not pre-assumed): default FAILs,
    all nine variants PASS, final target count = 6."""
    t = _T_DIRTY
    steps = [
        _dirty_model_step(t),
        ("data default (0x01 == delimiter -> must FAIL)",
         ["--job-type", "data", "--include-table", t], False),
        ("compare after failed load (-> must FAIL)",
         ["--job-type", "compare", "--include-table", t], False),
    ]
    variants = [
        ("x02", ["--column-value-separator", "x02"]),
        ("pipe", ["--column-value-separator", "|"]),
        ("x02 select-vsql", ["--column-value-separator", "x02", "--data-migration-way", "select-vsql"]),
        ("pipe select-vsql", ["--column-value-separator", "|", "--data-migration-way", "select-vsql"]),
        ("x02 copy-from", ["--column-value-separator", "x02", "--load-with-copy-from", "true"]),
        ("pipe copy-from", ["--column-value-separator", "|", "--load-with-copy-from", "true"]),
        ("replace-0x01", ["--do-replace-0x01", "true"]),
        ("replace-0x01 select-vsql", ["--do-replace-0x01", "true", "--data-migration-way", "select-vsql"]),
        ("replace-0x01 copy-from", ["--do-replace-0x01", "true", "--load-with-copy-from", "true"]),
    ]
    for name, flags in variants:
        steps.append(("data " + name, ["--job-type", "data", "--include-table", t] + flags, True))
        steps.append(("compare " + name, ["--job-type", "compare", "--include-table", t], True))
    for label, extra, expect in steps:
        if _run_expect(config, label, extra, expect) != 0:
            return 1
    return assert_target_count(t, 6)


def scenario_data_dirty_2(config):
    """Port of test_data_dirty_2_with_0x00.sh on public.tb_dirty_data_2 (a row
    carries a raw 0x00 byte). model, then:

      * default (gpfdist) load -> FAIL;
      * **``x02`` load -> FAIL on OUR stack (DIVERGES from the Java/JDBC env).**
        The gpfdist (default) way reads the source row via vertica_python; Vertica
        returns the 0x00 as 0xff and the driver's strict UTF-8 decode raises
        ``UnicodeDecodeError: can't decode byte 0xff`` BEFORE any delimiter is
        applied, so the separator is irrelevant. The Java comment itself flagged
        the x02 pass as env-specific ("strange in my opinion ... in java select
        with my vertica env"); this is Risk #1 (vertica-python vs JDBC dirty-byte
        parity), not a port bug.
      * select-vsql with the default UTF8 ext-table encoding -> FAIL (vsql dumps
        0x00 as 0xff to file; the target external table rejects 0xff for UTF8);
      * select-vsql + ``--extable-create-encoding LATIN1`` -> PASS (every byte is
        valid LATIN1, and the vsql path never goes through the Python decode), and
        the same with copy-from -> PASS. Both land all 13 rows.

    Baselines captured live on SynxDB4 4.5.5-rc.4 (not pre-assumed)."""
    t = _T_DIRTY2
    # The separator check samples rows in no fixed order. Sample the whole table, so
    # that the 0xff row is always in the sample and not only in some runs.
    sample_all = ["--column-value-separator-auto-adjust-sample-row-limit", "100"]
    steps = [
        _dirty_model_step(t),
        ("data default (0x00/0xff -> must FAIL)",
         ["--job-type", "data", "--include-table", t], False),
        ("compare after failed load (-> must FAIL)",
         ["--job-type", "compare", "--include-table", t], False),
        ("data x02 (vertica_python 0xff decode -> must FAIL; DIVERGES from Java)",
         ["--job-type", "data", "--include-table", t, "--column-value-separator", "x02"], False),
        ("compare after x02 (-> must FAIL)",
         ["--job-type", "compare", "--include-table", t], False),
        ("data pipe select-vsql, UTF8 ext table (0xff -> must FAIL)",
         ["--job-type", "data", "--include-table", t, "--column-value-separator", "|",
          "--data-migration-way", "select-vsql"], False),
        ("compare after vsql-UTF8 (-> must FAIL)",
         ["--job-type", "compare", "--include-table", t], False),
        ("data pipe select-vsql LATIN1 (-> PASS)",
         ["--job-type", "data", "--include-table", t, "--column-value-separator", "|",
          "--data-migration-way", "select-vsql", "--extable-create-encoding", "LATIN1"] + sample_all, True),
        ("compare vsql-LATIN1", ["--job-type", "compare", "--include-table", t], True),
        ("data pipe select-vsql copy-from LATIN1 (-> PASS)",
         ["--job-type", "data", "--include-table", t, "--column-value-separator", "|",
          "--data-migration-way", "select-vsql", "--load-with-copy-from", "true",
          "--extable-create-encoding", "LATIN1"] + sample_all, True),
        ("compare vsql-copy-from-LATIN1", ["--job-type", "compare", "--include-table", t], True),
    ]
    for label, extra, expect in steps:
        if _run_expect(config, label, extra, expect) != 0:
            return 1
    return assert_target_count(t, 13)


# --------------------------------------------------------------------------- #
# M11c-3c — partition clean-behavior (demo_3) + relative/symlinked config path.  #
# demo_3 asserts the SQL the data job EMITS to clear a destination partition      #
# before reload, across four source-table shapes (partitioned on month / year /  #
# date, and non-partitioned) × the two --behavior-option-* flags, plus six        #
# stat-column-value format-validation negatives. Target schema = csapXXX          #
# (mechanism-A collapse, warehouse self_test_target_schema_name); source tables   #
# come from csapdws.statis_m_y_d_nopart.table.sql (already in CLEAN_FILES, 4 rows  #
# each). add_partition/drop_partition UDFs verified live on db1test_synxdb.        #
# --------------------------------------------------------------------------- #
_WH_SCHEMA = "self_test_target_schema_name"       # schema-name=csapXXX


def _d3_neg(config, table, stat, value):
    """One demo_3 negative check: a malformed stat-column-value must FAIL with the
    format-validation error (not merely any non-zero)."""
    rc, out = _run_capture(config, ["--job-type", "data", "--include-table", table,
                                    "--stat-column", stat, "--stat-column-value", value], _WH_SCHEMA)
    msg = "invalid stat-column-value, parameter [%s], value [%s]" % (stat, value)
    ok = (rc != 0) and (msg in out)
    print("  -> neg %s=%s: rc=%d, format-error=%s: result [%s]"
          % (stat, value, rc, msg in out, "pass" if ok else "fail"))
    return 0 if ok else 1


def _d3_data(config, table, extra, tgt, want_count=4):
    """A demo_3 data load that must PASS; then assert the target row count unless
    ``want_count`` is None (used while seeding partitions one value at a time — the
    total only reaches 4 after every value is loaded, so the count is asserted once
    after the seed loop, exactly as the Java script does)."""
    rc, _ = _run_capture(config, ["--job-type", "data", "--include-table", table] + extra, _WH_SCHEMA)
    if rc != 0:
        print("  -> data %s %s: rc=%d: result [fail]" % (table, extra, rc))
        return 1
    if want_count is None:
        print("  -> data %s %s: rc=0: result [pass]" % (table, extra))
        return 0
    return assert_target_count(tgt, want_count)


def _d3_clean(config, table, tgt, flags, expect, unexpect):
    """A demo_3 clean-behavior check on statis_date 20230922: the load passes, the
    emitted partition-clean SQL matches expect/unexpect, and the target holds 4 rows."""
    base = ["--job-type", "data", "--include-table", table,
            "--stat-column", "statis_date", "--stat-column-value", "20230922"]
    rc, out = _run_capture(config, base + flags, _WH_SCHEMA)
    if rc != 0:
        print("  -> clean %s %s: rc=%d: result [fail]" % (table, flags, rc))
        return 1
    if _check_message(out, expect, unexpect) != 0:
        return 1
    return assert_target_count(tgt, 4)


# The three --behavior-option flag combos demo_3 drives, in order.
_D3_DEFAULT = []
_D3_TRUNC = ["--behavior-option-data-migration-clean-with-trunc-partition", "true"]
_D3_CHILD = ["--behavior-option-data-migration-clean-with-trunc-partition", "true",
             "--behavior-option-use-child-partition-table-name", "true"]


def scenario_demo_3(config):
    """Port of test_demo_model_data_compare_3.sh — the partition clean-behavior
    matrix. Verifies, by asserting the SQL the data job emits, how it clears a
    destination partition before reloading when the migration stat-column is or
    is not the table's partition column, under the two --behavior-option flags.

    Baselines captured live on SynxDB4 4.5.5-rc.4 (not pre-assumed). All four
    target tables settle at 4 rows throughout (clean-before-load is idempotent)."""
    S = "csapdws."
    D = "csapXXX."

    # ---- Section A: six stat-column-value format-validation negatives ----
    print("  -- negative stat-column-value checks --")
    tm = S + "t_year_month_day_part_m"
    for stat, val in [("statis_date", "202309"), ("statis_date", "2023"),
                      ("statis_month", "20230922"), ("statis_month", "2023"),
                      ("statis_year", "20230922"), ("statis_year", "202309")]:
        if _d3_neg(config, tm, stat, val) != 0:
            return 1

    # ---- Section B: month-partitioned table, migrate on statis_date ----
    print("  -- t_year_month_day_part_m (partition=statis_month) --")
    t, tgt = "t_year_month_day_part_m", D + "t_year_month_day_part_m"
    if _d3_model(config, S + t) != 0:
        return 1
    for mv in ("202309", "202310", "202410"):
        if _d3_data(config, S + t, ["--stat-column", "statis_month", "--stat-column-value", mv],
                    tgt, want_count=None) != 0:
            return 1
    if assert_target_count(tgt, 4) != 0:
        return 1
    add_m = "select add_partition('%st_year_month_day_part_m', '202309')" % D
    del_m = ("delete from %st_year_month_day_part_m  where ( statis_date = '20230922' ) "
             "and ( statis_month = '202309' )" % D)
    del_m_child = ("delete from %st_year_month_day_part_m_1_prt_p_202309  where "
                   "( statis_date = '20230922' ) and ( statis_month = '202309' )" % D)
    if _d3_clean(config, S + t, tgt, _D3_DEFAULT, [add_m, del_m], ["drop_partition"]) != 0:
        return 1
    if _d3_clean(config, S + t, tgt, _D3_TRUNC, [add_m, del_m],
                 ["drop_partition", "truncate partition"]) != 0:
        return 1
    if _d3_clean(config, S + t, tgt, _D3_CHILD, [add_m, del_m_child],
                 ["drop_partition", "truncate partition"]) != 0:
        return 1

    # ---- Section C: year-partitioned table, migrate on statis_date ----
    print("  -- t_year_month_day_part_y (partition=statis_year) --")
    t, tgt = "t_year_month_day_part_y", D + "t_year_month_day_part_y"
    if _d3_model(config, S + t) != 0:
        return 1
    for yv in ("2023", "2024"):
        if _d3_data(config, S + t, ["--stat-column", "statis_year", "--stat-column-value", yv],
                    tgt, want_count=None) != 0:
            return 1
    if assert_target_count(tgt, 4) != 0:
        return 1
    add_y = "select add_partition('%st_year_month_day_part_y', '2023')" % D
    del_y = ("delete from %st_year_month_day_part_y  where ( statis_date = '20230922' ) "
             "and ( statis_year = '2023' )" % D)
    del_y_child = ("delete from %st_year_month_day_part_y_1_prt_p_2023  where "
                   "( statis_date = '20230922' ) and ( statis_year = '2023' )" % D)
    if _d3_clean(config, S + t, tgt, _D3_DEFAULT, [add_y, del_y], ["drop_partition"]) != 0:
        return 1
    if _d3_clean(config, S + t, tgt, _D3_TRUNC, [add_y, del_y],
                 ["drop_partition", "truncate partition"]) != 0:
        return 1
    if _d3_clean(config, S + t, tgt, _D3_CHILD, [add_y, del_y_child],
                 ["drop_partition", "truncate partition"]) != 0:
        return 1

    # ---- Section D: date-partitioned table (partition col == stat col) ----
    print("  -- t_year_month_day_part_d (partition=statis_date) --")
    t, tgt = "t_year_month_day_part_d", D + "t_year_month_day_part_d"
    if _d3_model(config, S + t) != 0:
        return 1
    if _d3_data(config, S + t, ["--stat-column", "statis_date",
                                "--stat-column-value", "20230922,20230923,20231022,20241022"], tgt) != 0:
        return 1
    add_d = "select add_partition('%st_year_month_day_part_d', '20230922')" % D
    drop_d = "select drop_partition('%st_year_month_day_part_d', '20230922')" % D
    child_d = "from %st_year_month_day_part_d_1_prt_p_20230922" % D
    # partition col IS the stat col -> drop the whole partition (no add/delete)
    if _d3_clean(config, S + t, tgt, _D3_DEFAULT, [drop_d], ["add_partition", "delete"]) != 0:
        return 1
    # trunc -> add_partition + truncate partition (no drop, no delete)
    if _d3_clean(config, S + t, tgt, _D3_TRUNC, [add_d, "truncate partition"],
                 ["drop_partition", "delete"]) != 0:
        return 1
    if _d3_clean(config, S + t, tgt, _D3_CHILD, [add_d, "truncate partition", child_d],
                 ["drop_partition", "delete"]) != 0:
        return 1

    # ---- Section E: non-partitioned table -> plain delete ----
    print("  -- t_year_month_day_nopart (no partition) --")
    t, tgt = "t_year_month_day_nopart", D + "t_year_month_day_nopart"
    if _d3_model(config, S + t) != 0:
        return 1
    if _d3_data(config, S + t, [], tgt) != 0:                      # migrate all (no stat column)
        return 1
    del_np = "delete from %st_year_month_day_nopart  where ( statis_date = '20230922' )" % D
    no_part = ["drop_partition", "add_partition", "truncate partition"]
    if _d3_clean(config, S + t, tgt, _D3_DEFAULT, [del_np], no_part) != 0:
        return 1
    if _d3_clean(config, S + t, tgt, _D3_TRUNC, [del_np], no_part) != 0:
        return 1
    if _d3_clean(config, S + t, tgt, _D3_CHILD, [del_np],
                 no_part + ["t_year_month_day_nopart_1_prt_p"]) != 0:
        return 1
    return 0


def _d3_model(config, table):
    rc, _ = _run_capture(config, ["--job-type", "model", "--include-table", table,
                                  "--create-schema-if-not-exist", "true",
                                  "--drop-before-create", "true"], _WH_SCHEMA)
    print("  -> model %s: rc=%d: result [%s]" % (table, rc, "pass" if rc == 0 else "fail"))
    return rc


def scenario_data_dirty_relpath(config):
    """Port of test_data_dirty_new_same_content_but_diff_run_config_path.sh. The
    Java script symlinks ``run.sh`` + the config into the CWD and re-runs the 0x01
    dirty pipeline through the relative paths — a shell-wrapper concern that our
    in-process driver (no run.sh) does not have. The portable intent is that the
    tool loads a config given by a **relative, symlinked** path; we assert exactly
    that by symlinking the generated config dir's files into a scratch CWD and
    driving a dirty 0x01 subset (default load must FAIL, x02 must PASS) with
    ``--config ./v2h-current.json``. The tool resolves the companion files
    (v2h.json, columns_list) against the given config path's own directory, i.e.
    the CWD here, so every config file is symlinked alongside — mirroring the Java
    script running wholly through a relative, symlinked config path."""
    t = _T_DIRTY
    cfg_dir = os.path.dirname(config)                 # real config directory
    rel_name = os.path.basename(config)               # v2h-current.json
    link_dir = os.path.join(_WORK, "relpath")
    if os.path.isdir(link_dir):
        shutil.rmtree(link_dir)
    os.makedirs(link_dir)
    for fn in os.listdir(cfg_dir):                     # symlink config + its companions
        os.symlink(os.path.join(cfg_dir, fn), os.path.join(link_dir, fn))
    prev = os.getcwd()
    os.chdir(link_dir)
    try:
        rel_cfg = "./" + rel_name
        steps = [
            ("model (relative symlinked config)",
             ["--job-type", "model", "--create-schema-if-not-exist", "true",
              "--drop-before-create", "true", "--include-table", t], True),
            ("data default (0x01 == delimiter -> must FAIL)",
             ["--job-type", "data", "--include-table", t], False),
            ("data x02 (-> PASS)",
             ["--job-type", "data", "--include-table", t, "--column-value-separator", "x02"], True),
            ("compare x02", ["--job-type", "compare", "--include-table", t], True),
        ]
        for label, extra, expect in steps:
            if _run_expect(rel_cfg, label, extra, expect) != 0:
                return 1
    finally:
        os.chdir(prev)
    return assert_target_count(t, 6)


_C3 = ["data_boundary", "data_dirty", "data_dirty_2", "demo_3", "data_dirty_relpath"]


def scenario_c3(config):
    """Run the M11c-3 group landed so far; fail if any sub-scenario fails."""
    bad = 0
    for name in _C3:
        print("\n---- c3 sub-scenario [%s] ----" % name)
        if SCENARIOS[name](config) != 0:
            print("  ==> [%s] FAIL" % name)
            bad = 1
    return bad


# --------------------------------------------------------------------------- #
# M11d — HDFS data way                                                        #
# --------------------------------------------------------------------------- #
def _hdfs_data_compare(config, value, data_extra, source_wh="self_test_source", clean=True):
    """One HDFS-way data + compare pair on csapdws.t_datasplit at ``value``. The
    Java scripts clean HDFS (clean_hdfs_testdata) before each step, so do that
    first unless told otherwise (the second clean-action=execute run deliberately
    does not — the tool's own execute already removed the split dir). compare reads
    source stats over a normal connection (way-agnostic) via the same warehouse.
    Returns 0 only if both the data and the compare step pass."""
    if clean:
        _clean_hdfs()
    rc = run_tool(["--config", config, "--job-type", "data", "--include-table", _T_SPLIT,
                   "--stat-column", "statis_date", "--stat-column-value", value,
                   "--source-warehouse", source_wh,
                   "--target-warehouse", "self_test_target", *data_extra])
    if rc != 0:
        return rc
    return run_tool(["--config", config, "--job-type", "compare", "--include-table", _T_SPLIT,
                     "--stat-column", "statis_date", "--stat-column-value", value,
                     "--source-warehouse", source_wh,
                     "--target-warehouse", "self_test_target"])


def scenario_data_split_hdfs(config):
    """Port of test_data_split_hdfs.sh on csapdws.t_datasplit — the HDFS data way
    end to end (Vertica EXPORT TO PARQUET over webhdfs -> datalake_fdw read-in),
    then data-split over HDFS, the in-config-file HDFS warehouse, and the
    clean-action=execute (delete HDFS data) path run twice for idempotency. Every
    step must pass; HDFS is cleaned (recursive WebHDFS DELETE) before each step,
    exactly as the Java clean_hdfs_testdata did.

    Env divergence (faithful, not a port bug): the Java EXPORT URL cluster was
    empty (Vertica's configured default namenode); this CE source has none, so
    every HDFS step passes an explicit --hdfs-folder-root-cluster-name host:9870."""
    exp = os.path.join(_SCRIPTS, "data_split_col_exp.txt")   # minute(to_timestamp(c2,...))
    col = os.path.join(_SCRIPTS, "data_split_col.txt")       # c3\nc4 (multi-line split cols)

    # model: schema + empty target table, drop-before-create
    _clean_hdfs()
    rc = run_tool(["--config", config, "--job-type", "model",
                   "--create-schema-if-not-exist", "true", "--drop-before-create", "true",
                   "--include-table", _T_SPLIT, "--source-warehouse", "self_test_source",
                   "--target-warehouse", "self_test_target"])
    if rc != 0:
        return rc

    steps = [
        # label, value, data_extra, source_wh, clean-before
        ("baseline gpfdist",          "20231122",          [], "self_test_source", False),
        ("hdfs basic",                "20231122",          _hdfs_opts("print"), "self_test_source", True),
        ("hdfs split expr-file",      "20231122",          _hdfs_opts("print") + ["--data-split-column-expression-file", exp], "self_test_source", True),
        ("hdfs split col-file",       "20231122",          _hdfs_opts("print") + ["--data-split-column-expression-file", col], "self_test_source", True),
        ("hdfs split c3,c4 range",    "20231122-20231123", _hdfs_opts("print") + ["--data-split-column", "c3,c4"], "self_test_source", True),
        ("hdfs split c3",             "20231122",          _hdfs_opts("print") + ["--data-split-column", "c3"], "self_test_source", True),
        ("hdfs via config warehouse", "20231122",          [], "self_test_source_with_hdfs", True),
        ("hdfs clean-action execute", "20231122",          _hdfs_opts("execute"), "self_test_source", True),
        # re-run execute without an external clean: the tool's own execute already
        # removed the split dir (Java leaves clean_hdfs_testdata commented out here).
        ("hdfs execute re-run",       "20231122",          _hdfs_opts("execute"), "self_test_source", False),
    ]
    for label, value, data_extra, src_wh, clean in steps:
        print("\n---- data_split_hdfs step [%s] @%s ----" % (label, value))
        rc = _hdfs_data_compare(config, value, data_extra, source_wh=src_wh, clean=clean)
        if rc != 0:
            print("  -> %s: result [fail] (rc=%d)" % (label, rc))
            return rc
        print("  -> %s: result [pass]" % label)
    return 0


def scenario_data_split_hdfs_2(config):
    """Port of test_data_split_hdfs_2.sh — in the Java asset everything after the
    first HDFS step is dead code (``exit 0``), so the live portion is: model ->
    baseline data+compare -> one HDFS data+compare that sets
    --hdfs-folder-root-cluster-name. Java passed the DSN cluster alias ``mycluster``;
    this env has no such alias, so we pass the real EXPORT cluster host:9870 (the
    same override path). Asserts the folder-root-cluster-name override round-trips."""
    _clean_hdfs()
    rc = run_tool(["--config", config, "--job-type", "model",
                   "--create-schema-if-not-exist", "true", "--drop-before-create", "true",
                   "--include-table", _T_SPLIT, "--source-warehouse", "self_test_source",
                   "--target-warehouse", "self_test_target"])
    if rc != 0:
        return rc
    rc = _hdfs_data_compare(config, "20231122", [], clean=False)    # baseline gpfdist
    if rc != 0:
        return rc
    return _hdfs_data_compare(config, "20231122", _hdfs_opts("print"))


def scenario_big_dataset(config):
    """Port of test_data_migration_way_big_dataset.sh on public.perf_test1 — the
    wide (52-col) COPY-loaded big-dataset table built by tests/e2e_init_source.py
    (load_perf_test1, V2S_PERF_ROWS rows). One model (drop-before-create true),
    then a FULL-TABLE (no stat-column) data + compare across all four
    --data-migration-way values: default (gpfdist), select-together, select-fetch
    and hdfs. Every step must pass (each data run reloads the whole target, so
    compare == source every time); the HDFS step cleans HDFS first and uses
    clean-action=execute, exactly as the Java script did. A final target-count
    assertion confirms the last (HDFS) way landed all rows."""
    rc = run_tool(["--config", config, "--job-type", "model",
                   "--create-schema-if-not-exist", "true", "--drop-before-create", "true",
                   "--include-table", _T_PERF, "--source-warehouse", "self_test_source",
                   "--target-warehouse", "self_test_target"])
    if rc != 0:
        return rc

    def data_then_compare(data_extra, clean_hdfs=False):
        if clean_hdfs:
            _clean_hdfs()
        rc = run_tool(["--config", config, "--job-type", "data", "--include-table", _T_PERF,
                       "--source-warehouse", "self_test_source",
                       "--target-warehouse", "self_test_target", *data_extra])
        if rc != 0:
            return rc
        return run_tool(["--config", config, "--job-type", "compare", "--include-table", _T_PERF,
                         "--source-warehouse", "self_test_source",
                         "--target-warehouse", "self_test_target"])

    ways = [
        ("default (gpfdist)", []),
        ("select-together",   ["--data-migration-way", "select-together"]),
        ("select-fetch",      ["--data-migration-way", "select-fetch"]),
        ("hdfs",              _hdfs_opts("execute")),
    ]
    for label, extra in ways:
        print("\n---- big_dataset way [%s] ----" % label)
        rc = data_then_compare(extra, clean_hdfs=(label == "hdfs"))
        if rc != 0:
            print("  -> %s: result [fail] (rc=%d)" % (label, rc))
            return rc
        print("  -> %s: result [pass]" % label)
    return assert_target_count(_T_PERF, int(_env("V2S_PERF_ROWS", "2000")))


def scenario_hd_has_more_cols_hdfs(config):
    """Port of the HDFS tail of
    test_pipeline_model_data_compare_case_hd_has_more_cols.sh (the NON-``_new``
    script). Its non-HDFS head — migrate csapdws.t_datasplit, ALTER the target to
    add 3 columns absent on the source, re-migrate — is already covered by
    scenario_hd_has_more_cols (M11c-2b); here we add the HDFS portion that only the
    non-``_new`` script has: after the target is widened, migrate over the HDFS data
    way into the wider target — basic, then with --data-split-column c3 — comparing
    each time. Proves the HDFS way loads a target that has more columns than the
    source migrates. Self-contained (does its own model + widen) so it runs in the
    `d` group without the c2b head.

    NOTE: PORTING_PLAN names the M11d script ``..._new.sh`` for this tail, but that
    is a typo — ``_new.sh`` has NO HDFS steps; the real HDFS tail lives only in the
    non-``_new`` script, which is what this scenario ports."""
    tgt = "csapdws.t_datasplit"
    _clean_hdfs()
    rc = run_tool(["--config", config, "--job-type", "model",
                   "--create-schema-if-not-exist", "true", "--drop-before-create", "true",
                   "--include-table", _T_SPLIT, "--source-warehouse", "self_test_source",
                   "--target-warehouse", "self_test_target"])
    if rc != 0:
        return rc
    # widen the target: 3 columns the source does not have (the "hd has more cols" case)
    _dst_exec("alter table %s add column c_xx_1 int, add column c_xx_2 timestamp, "
              "add column c_xx_3 varchar" % tgt)
    ncols = _dst_scalar("select count(*) from information_schema.columns "
                        "where table_schema='csapdws' and table_name='t_datasplit'")
    print("  -> after ALTER add 3 cols: target col count=%d (want 7): result [%s]"
          % (ncols, "pass" if ncols == 7 else "fail"))
    if ncols != 7:
        return 1
    # HDFS way into the widened target: basic, then data-split on c3.
    for label, extra in [("hdfs basic", _hdfs_opts("print")),
                         ("hdfs split c3", _hdfs_opts("print") + ["--data-split-column", "c3"])]:
        print("\n---- hd_has_more_cols_hdfs step [%s] ----" % label)
        rc = _hdfs_data_compare(config, "20231122", extra)      # clean=True by default
        if rc != 0:
            print("  -> %s: result [fail] (rc=%d)" % (label, rc))
            return rc
        print("  -> %s: result [pass]" % label)
    return 0


_D = ["data_split_hdfs", "data_split_hdfs_2", "big_dataset", "hd_has_more_cols_hdfs"]


def scenario_d(config):
    """Run the whole M11d group landed so far; fail if any sub-scenario fails."""
    bad = 0
    for name in _D:
        print("\n---- d sub-scenario [%s] ----" % name)
        if SCENARIOS[name](config) != 0:
            print("  ==> [%s] FAIL" % name)
            bad = 1
    return bad


# --------------------------------------------------------------------------- #
# M11e — negative / destructive-safety paths                                  #
# --------------------------------------------------------------------------- #
# Target tables land in the SOURCE schema here (self_test_target is pass-through,
# M11c-1), so the catalog/count assertions use csapdws — where the Java script used
# csapXXX only because its self_test_target mapped there. The negative intent is
# schema-agnostic.
_T_PK = "csapdws.t_pk"


def scenario_negative(config):
    """Port of test_negative_scenario.sh — destructive-safety negative paths, in
    three live blocks (A/B/C). The headline guarantee: a MIS-issued job (wrong
    stat-column, bad distribution column, nonexistent table/period, missing args)
    must FAIL CLEANLY and never destroy or silently alter target data.

    The Java script's fourth block (D — python-conversion negatives: an existing vs
    a nonexistent ``--include-python``) is OFFLINE conversion, and its correctness is
    the domain of the python corpus; it is covered as offline pytest cases (M11e-3,
    where ApplicationPythonMigrationJob is driven directly so the folder-root path
    re-rooting is handled), not here in the live e2e.

    Faithful-port notes:
      * Target schema is csapdws (pass-through), not the Java csapXXX.
      * The Java ``\\d``-diff / ``count``-diff vs committed ``.expect`` files are
        replaced by direct catalog assertions (to_regclass / count) — same intent,
        no Enterprise-``\\d``-format or host hard-coding (c-2b / demo_3 precedent).
      * Many Java cases run with NO exit-code check — correctness is proven by the
        catalog/count state AFTER, not by the tool's rc. That semantics is preserved:
        such steps run with rc ignored and the block's assertion is the catalog check.
      * Setup steps are strict (must pass, else the block is meaningless -> return).
        The negative cases accumulate into ``bad`` so one run reports every failure."""
    T = _T_SPLIT            # csapdws.t_datasplit
    bad = 0

    def expect(label, extra, want_pass):
        return _run_expect(config, label, extra, want_pass)

    def run_ignore(label, jobtype, extra):
        print("\n-- %s (rc ignored; verified by catalog/count) --" % label)
        run_tool(["--config", config, "--job-type", jobtype, "--create-schema-if-not-exist", "true",
                  *extra, "--source-warehouse", "self_test_source",
                  "--target-warehouse", "self_test_target"])

    # ===== Block A: wrong stat-column must NOT delete data (t_datasplit) ===== #
    print("\n======== negative Block A: wrong stat-column must not delete data ========")
    if _model(config, T, "self_test_target", "--drop-before-create", "true") != 0:
        return 1
    da = ["--job-type", "data", "--include-table", T, "--stat-column", "statis_date"]
    ca = ["--job-type", "compare", "--include-table", T, "--stat-column", "statis_date"]
    if expect("A setup data @20231122,20231123", da + ["--stat-column-value", "20231122,20231123"], True):
        return 1
    if expect("A setup compare @20231122,20231123", ca + ["--stat-column-value", "20231122,20231123"], True):
        return 1
    # drop just the 20231123 rows on the (pass-through) target, then prove the tool
    # neither wipes 20231122 (A1 must fail WITHOUT deleting) nor hides the 20231123 gap.
    # statis_date is varchar on the target (compare emits where statis_date='…'), so
    # the value must be quoted — a bare integer errors on PG14 (SynxDB4) strict typing,
    # where the Java HashData env auto-cast it.
    _dst_exec("delete from %s where statis_date='20231123'" % T)
    bad |= expect("A1 data bad-stat-col (expect FAIL, must not delete)",
                  ["--job-type", "data", "--include-table", T,
                   "--stat-column", "statis_date_xxx", "--stat-column-value", "20231122"], False)
    bad |= expect("A2 compare @20231122 (expect PASS: data intact)",
                  ca + ["--stat-column-value", "20231122"], True)
    bad |= expect("A3 compare @20231123 (expect FAIL: rows deleted on target)",
                  ca + ["--stat-column-value", "20231123"], False)
    bad |= expect("A4 compare bad-stat-col (expect FAIL)",
                  ["--job-type", "compare", "--include-table", T,
                   "--stat-column", "statis_date_xxx", "--stat-column-value", "20231122"], False)

    # ===== Block B: model negative must NOT re-create dropped tables ===== #
    print("\n======== negative Block B: model negative must not re-create dropped tables ========")
    if _model(config, _T_PK, "self_test_target", "--drop-before-create", "true") != 0:
        return 1
    if _model(config, T, "self_test_target", "--drop-before-create", "true") != 0:
        return 1
    _dst_exec("drop table %s" % _T_PK)
    _dst_exec("drop table %s" % T)
    run_ignore("B1 model existing table + bad dist-col", "model",
               ["--drop-before-create", "true", "--include-table", _T_PK, "--table-distribution-column", "abcdefg"])
    run_ignore("B2 model other table + bad dist-col", "model",
               ["--drop-before-create", "true", "--include-table", "csapdws.t_boundrary_data", "--table-distribution-column", "abcdefg"])
    run_ignore("B3 model nonexistent table + bad dist-col", "model",
               ["--drop-before-create", "true", "--include-table", "csapdws.t_not_exist_xxx", "--table-distribution-column", "abcdefg"])
    run_ignore("B4 model nonexistent table", "model",
               ["--drop-before-create", "true", "--include-table", "csapdws.t_not_exist_xxx"])
    run_ignore("B5 model with no --include-table", "model", ["--drop-before-create", "true"])
    bad |= assert_target_exists(_T_PK, want=False)
    bad |= assert_target_exists(T, want=False)

    # ===== Block C: data negative must NOT reload emptied tables ===== #
    print("\n======== negative Block C: data negative must not reload emptied tables ========")
    if _model(config, "%s,%s" % (_T_PK, T), "self_test_target", "--drop-before-create", "true") != 0:
        return 1
    if expect("C setup data t_datasplit @20231122", da + ["--stat-column-value", "20231122"], True):
        return 1
    if expect("C setup data t_pk", ["--job-type", "data", "--include-table", _T_PK], True):
        return 1
    if expect("C setup compare t_datasplit @20231122", ca + ["--stat-column-value", "20231122"], True):
        return 1
    if expect("C setup compare t_pk", ["--job-type", "compare", "--include-table", _T_PK], True):
        return 1
    _dst_exec("delete from %s" % _T_PK)
    _dst_exec("delete from %s" % T)
    run_ignore("C1 data nonexistent period @20230101", "data",
               ["--include-table", T, "--stat-column", "statis_date", "--stat-column-value", "20230101"])
    run_ignore("C2 data bad stat-col", "data",
               ["--include-table", T, "--stat-column", "statis_date_not_exist", "--stat-column-value", "20231122"])
    run_ignore("C3 data nonexistent table", "data", ["--include-table", "csapdws.t_not_exist_xxx"])
    run_ignore("C4 data with no args", "data", [])
    bad |= assert_target_count(_T_PK, 0)
    bad |= assert_target_count(T, 0)

    print("\n======== negative overall (blocks A/B/C): result [%s] ========"
          % ("pass" if bad == 0 else "fail"))
    return bad


# --------------------------------------------------------------------------- #
# M11e-2 — python demos (collate"C" toggle + model-side partition column)      #
# The commu_day model/data/compare pipeline (scenario_commu_day), the python   #
# conversion diffs (test_python_corpus.py), and the data-clean partition matrix #
# (scenario_demo_3, c-3c) are already covered; these scenarios add only the     #
# net-new LIVE DDL behaviour, catalog-asserted (not the Java psql \d diff).     #
# --------------------------------------------------------------------------- #
_T_NOPART = "csapdws.tb_dws_ct_vona_commu_day_nopart"


def _dst_varchar_collations(table):
    """(n_c, n_total): how many of the target table's char/text columns use the
    'C' collation, and how many such columns there are in total."""
    schema, _, name = table.partition(".")
    conn = _dst_conn()
    try:
        cur = conn.cursor()
        cur.execute("""
            select count(*) filter (where co.collname = 'C'), count(*)
            from pg_attribute a
            join pg_class c on c.oid = a.attrelid
            join pg_namespace n on n.oid = c.relnamespace
            join pg_type t on t.oid = a.atttypid
            left join pg_collation co on co.oid = a.attcollation
            where n.nspname = %s and c.relname = %s
              and a.attnum > 0 and not a.attisdropped
              and t.typname in ('varchar', 'bpchar', 'text')
        """, (schema, name))
        return cur.fetchone()
    finally:
        conn.close()


def _dst_partition_col(table):
    """The target table's first partition-key column name, or None if the table is
    not partitioned (pg_partitioned_table has no row for it)."""
    schema, _, name = table.partition(".")
    conn = _dst_conn()
    try:
        cur = conn.cursor()
        cur.execute("""
            select (select a.attname from pg_attribute a
                      where a.attrelid = c.oid and a.attnum = p.partattrs[0])
            from pg_class c
            join pg_namespace n on n.oid = c.relnamespace
            join pg_partitioned_table p on p.partrelid = c.oid
            where n.nspname = %s and c.relname = %s
        """, (schema, name))
        row = cur.fetchone()
        return row[0] if row else None
    finally:
        conn.close()


def scenario_demo_python(config):
    """Port of test_demo_model_data_compare_python.sh — the net-new LIVE coverage:
    the collate"C" toggle's effect on the target DDL. (The commu_day model/data/compare
    pipeline is scenario_commu_day; the python-conversion diffs are byte-exact in
    test_python_corpus.py — sp_* default + no_collateC — so neither is re-done here.)
    Asserts: default model adds COLLATE "C" to every target char/text column; the CLI
    --do-add-collateC false omits it; the self_test_target_no_collateC warehouse (config
    path) omits it; and the (collate"C") table still loads + compares end to end."""
    T = _ANCHOR            # csapdws.tb_dws_ct_vona_commu_day

    def collate_check(label, expect_c):
        nc, tot = _dst_varchar_collations(T)
        ok = tot > 0 and (nc == tot if expect_c else nc == 0)
        print("  -> %s: %d/%d char cols COLLATE \"C\" (want %s): result [%s]"
              % (label, nc, tot, "all" if expect_c else "none", "pass" if ok else "fail"))
        return 0 if ok else 1

    # default: collate"C" ON, then prove the collate"C" table loads + compares
    if _model(config, T, "self_test_target", "--drop-before-create", "true") != 0:
        return 1
    bad = collate_check("default model", True)
    rc = run_tool(["--config", config, "--job-type", "data", "--include-table", T,
                   "--stat-column", "statis_date", "--stat-column-value", "20230920",
                   "--source-warehouse", "self_test_source", "--target-warehouse", "self_test_target"])
    if rc == 0:
        rc = run_tool(["--config", config, "--job-type", "compare", "--include-table", T,
                       "--stat-column", "statis_date", "--stat-column-value", "20230920",
                       "--source-warehouse", "self_test_source", "--target-warehouse", "self_test_target"])
    print("  -> default collate\"C\" data+compare @20230920: result [%s]" % ("pass" if rc == 0 else "fail"))
    bad |= (0 if rc == 0 else 1)

    # collate"C" OFF via the CLI flag
    if _model(config, T, "self_test_target", "--drop-before-create", "true",
              "--do-add-collateC", "false") != 0:
        return 1
    bad |= collate_check("model --do-add-collateC false (CLI)", False)

    # collate"C" OFF via the config warehouse
    if _model(config, T, "self_test_target_no_collateC", "--drop-before-create", "true") != 0:
        return 1
    bad |= collate_check("model self_test_target_no_collateC (config)", False)

    print("\n======== demo_python overall: result [%s] ========" % ("pass" if bad == 0 else "fail"))
    return bad


def scenario_demo_python_2(config):
    """Port of test_demo_model_data_compare_python_2.sh — the net-new LIVE coverage:
    model-side --table-partition-column on a non-partitioned-source real table, and the
    --behavior-option-table-create-ignore-specify-partition-column toggle. (The data-clean
    drop/trunc/child-partition matrix overlaps scenario_demo_3 (c-3c); the python
    drop_partition conversion is byte-exact in test_python_corpus.py — neither is re-done.)
    Asserted via pg_partitioned_table (replacing the Java psql \\d diff): specify ->
    target partitioned by statis_date; ignore -> target NOT partitioned; then prove the
    specified-partition table loads + compares."""
    T = _T_NOPART          # csapdws.tb_dws_ct_vona_commu_day_nopart (source: not partitioned)

    # specify: target partitioned by statis_date
    if _model(config, T, "self_test_target", "--drop-before-create", "true",
              "--table-partition-column", "statis_date") != 0:
        return 1
    pc = _dst_partition_col(T)
    ok = (pc == "statis_date")
    print("  -> specify --table-partition-column statis_date: target part_col=%s (want statis_date): result [%s]"
          % (pc, "pass" if ok else "fail"))
    bad = 0 if ok else 1

    # ignore: the specified partition column is ignored -> target NOT partitioned
    if _model(config, T, "self_test_target", "--drop-before-create", "true",
              "--table-partition-column", "statis_date",
              "--behavior-option-table-create-ignore-specify-partition-column", "true") != 0:
        return 1
    pc2 = _dst_partition_col(T)
    ok2 = (pc2 is None)
    print("  -> ignore-specify-partition-column: target partitioned=%s (want NOT partitioned): result [%s]"
          % (pc2 is not None, "pass" if ok2 else "fail"))
    bad |= 0 if ok2 else 1

    # re-create with the partition column, then prove data + compare on the partitioned table
    if _model(config, T, "self_test_target", "--drop-before-create", "true",
              "--table-partition-column", "statis_date") != 0:
        return 1
    rc = run_tool(["--config", config, "--job-type", "data", "--include-table", T,
                   "--stat-column", "statis_date", "--stat-column-value", "20230920",
                   "--source-warehouse", "self_test_source", "--target-warehouse", "self_test_target"])
    if rc == 0:
        rc = run_tool(["--config", config, "--job-type", "compare", "--include-table", T,
                       "--stat-column", "statis_date", "--stat-column-value", "20230920",
                       "--source-warehouse", "self_test_source", "--target-warehouse", "self_test_target"])
    print("  -> partitioned-table data+compare @20230920: result [%s]" % ("pass" if rc == 0 else "fail"))
    bad |= (0 if rc == 0 else 1)

    print("\n======== demo_python_2 overall: result [%s] ========" % ("pass" if bad == 0 else "fail"))
    return bad


_E = ["negative", "demo_python", "demo_python_2"]


def scenario_e(config):
    """Run the whole M11e group landed so far; fail if any sub-scenario fails."""
    bad = 0
    for name in _E:
        print("\n---- e sub-scenario [%s] ----" % name)
        if SCENARIOS[name](config) != 0:
            print("  ==> [%s] FAIL" % name)
            bad = 1
    return bad


_C1 = ["pipeline", "pipeline_orientation", "pipeline_vsql", "multiple_period",
       "multi_table", "dup_dist_col", "pk_uk", "diff_target_table_name"]


def scenario_c1(config):
    """Run the whole M11c-1 group; fail if any sub-scenario fails."""
    bad = 0
    for name in _C1:
        print("\n---- c1 sub-scenario [%s] ----" % name)
        if SCENARIOS[name](config) != 0:
            print("  ==> [%s] FAIL" % name)
            bad = 1
    return bad


# --------------------------------------------------------------------------- #
# run_e2e_data_test_diff_parameters.sh: the same scripts under 11 configurations #
# --------------------------------------------------------------------------- #
# data_test_diff_parameters.list.txt, in its order. test_pipeline_model_data_compare_new.sh is
# three scenarios here.
_MATRIX_SCENARIOS = [
    "diff_target_table_name", "pipeline", "schema_map_json", "pipeline_orientation",
    "data_separator", "data_batch_size", "data_extra_where", "data_boundary", "data_split",
    "hd_has_more_cols", "dup_dist_col", "multiple_period", "multi_table", "pk_uk"]

_GPFDIST = "start gpfdist with command"
_COPY = "sql [COPY "
_FOREIGN = "create foreign table"
# case -> (way, COPY, encoding, replace 0x00 and 0x01, separate gpfdist, in the log, not in the log).
# Case 6_3 (6_2 behind nginx) is commented out in the Java script as well.
_MATRIX = {
    "1": ("select-together", False, "UTF8", False, False, [_GPFDIST, "ENCODING 'UTF8'"], [_COPY]),
    "1_1": ("select-together", False, "LATIN1", False, False,
            [_GPFDIST, "ENCODING 'LATIN1'"], [_COPY, "ENCODING 'UTF8'"]),
    "1_2": ("select-together", False, "UTF8", True, False, [_GPFDIST], [_COPY]),
    "4": ("select-vsql", False, "UTF8", False, False, [_GPFDIST, "vsql script path"], [_COPY]),
    "4_1": ("select-vsql", False, "UTF8", True, False, [_GPFDIST, "vsql script path"], [_COPY]),
    "2": ("select-fetch", False, "UTF8", False, False, [_GPFDIST], [_COPY]),
    "3": ("hdfs", False, "UTF8", False, False, ["EXPORT TO PARQUET", _FOREIGN], [_COPY]),
    "5_1": ("select-together", True, "UTF8", False, False, [_COPY], [_GPFDIST]),
    "5_2": ("select-vsql", True, "UTF8", False, False, [_COPY, "vsql script path"], [_GPFDIST]),
    "6_1": ("select-together", False, "UTF8", False, True, ["location ('gpfdist://"],
            [_GPFDIST, _COPY]),
    "6_2": ("select-vsql", False, "UTF8", False, True,
            ["location ('gpfdist://", "vsql script path"], [_GPFDIST, _COPY]),
}


def _matrix_case(config, case):
    """All scenarios with the parameters of one case in the config file, as in Java. Each
    scenario logs to its own file. Checks that the parameters are in effect in every data job
    and that the log shows the path they stand for, not only that the jobs succeed."""
    way, copy, encoding, replace, separate, expect, unexpect = _MATRIX[case]
    want = {"data-migration-way": way, "load-with-copy-from": copy,
            "extable-create-encoding": encoding, "do-replace-0x00": replace,
            "do-replace-0x01": replace, "use-separate-gpfdist": separate}
    with open(config, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg.update({k: str(v).lower() if isinstance(v, bool) else v for k, v in want.items()})

    work = os.path.join(_WORK, "matrix_" + case)
    if os.path.isdir(work):
        shutil.rmtree(work)
    data_dir = os.path.join(work, "gpfdist", "v2s_data")
    os.makedirs(data_dir)
    if way == "hdfs":
        _clean_hdfs()
        cfg.update({"hdfs-cluster-name": _hdfs_cluster_label(), "hdfs-host": _hdfs_host(),
                    "hdfs-port": _hdfs_webhdfs_port(), "hdfs-folder-root": _hdfs_folder_root(),
                    "hdfs-folder-root-cluster-name": _hdfs_export_cluster(),
                    "hdfs-tabledata-clean-action": "execute",
                    "hdfs-tabledata-clean-user": _hdfs_clean_user()})

    with contextlib.ExitStack() as stack:
        if separate:
            _proc, port = stack.enter_context(
                _own_gpfdist(os.path.dirname(data_dir), os.path.join(work, "gpfdist.log")))
            cfg.update({"separate-gpfdist-datadir": data_dir,
                        "separate-gpfdist-host": os.environ.get("VT2HD_CONTAINER_HOST_IP")
                        or socket.gethostbyname(socket.gethostname()),
                        "separate-gpfdist-port": str(port),
                        "separate-gpfdist-external-table-path": "v2s_data"})
        case_config = os.path.join(os.path.dirname(config), "v2h-matrix-%s.json" % case)
        with open(case_config, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)

        bad = 0
        for name in _MATRIX_SCENARIOS:
            log = os.path.join(work, name + ".log")
            del _DATA_RUNS[:]
            started = time.time()
            with open(log, "w", encoding="utf-8") as f, \
                    contextlib.redirect_stdout(f), contextlib.redirect_stderr(f):
                rc = SCENARIOS[name](case_config)
            with open(log, encoding="utf-8", errors="replace") as f:
                text = f.read()
            problems = [] if rc == 0 else ["rc=%s" % rc]
            if not _DATA_RUNS:
                problems.append("no data job")
            for argv, actual in _DATA_RUNS:
                # test_data_boundary_data_2.sh sets the way itself in one step
                own = {"data-migration-way"} if "--data-migration-way" in argv else set()
                problems += ["%s is %s" % (k, actual[k]) for k in want
                             if k not in own and actual[k] != want[k]]
            # dup_dist_col has no rows, so nothing is loaded
            if name != "dup_dist_col":
                problems += ["not in the log: " + m for m in expect if m not in text]
            problems += ["in the log: " + m for m in unexpect if m in text]
            print("  matrix %-4s %-24s %3d data jobs %4ds  %s" % (
                case, name, len(_DATA_RUNS), time.time() - started,
                "FAIL %s, see %s" % (sorted(set(problems)), log) if problems else "PASS"), flush=True)
            bad |= bool(problems)
    return int(bad)


def scenario_matrix(config):
    """All cases, about 20 minutes. ``matrix_1_1`` runs one; cases that run at the same time
    need their own V2S_DST_DB and V2S_E2E_WORKDIR."""
    return int(any([_matrix_case(config, case) for case in _MATRIX]))


SCENARIOS = {
    "empty_table": scenario_empty_table,
    "commu_day": scenario_commu_day,
    "pipeline": scenario_pipeline,
    "pipeline_orientation": scenario_pipeline_orientation,
    "pipeline_vsql": scenario_pipeline_vsql,
    "multiple_period": scenario_multiple_period,
    "multi_table": scenario_multi_table,
    "dup_dist_col": scenario_dup_dist_col,
    "pk_uk": scenario_pk_uk,
    "diff_target_table_name": scenario_diff_target_table_name,
    "c1": scenario_c1,
    "schema_name_map": scenario_schema_name_map,
    "schema_map_json": scenario_schema_map_json,
    "c1b": scenario_c1b,
    "data_batch_size": scenario_data_batch_size,
    "data_separator": scenario_data_separator,
    "data_extra_where": scenario_data_extra_where,
    "data_split": scenario_data_split,
    "separate_gpfdist": scenario_separate_gpfdist,
    "c2": scenario_c2,
    "model_statis_date": scenario_model_statis_date,
    "model_statis_month": scenario_model_statis_month,
    "hd_has_more_cols": scenario_hd_has_more_cols,
    "c2b": scenario_c2b,
    "data_boundary": scenario_data_boundary,
    "data_dirty": scenario_data_dirty,
    "data_dirty_2": scenario_data_dirty_2,
    "demo_3": scenario_demo_3,
    "data_dirty_relpath": scenario_data_dirty_relpath,
    "c3": scenario_c3,
    "data_split_hdfs": scenario_data_split_hdfs,
    "data_split_hdfs_2": scenario_data_split_hdfs_2,
    "big_dataset": scenario_big_dataset,
    "hd_has_more_cols_hdfs": scenario_hd_has_more_cols_hdfs,
    "d": scenario_d,
    "negative": scenario_negative,
    "demo_python": scenario_demo_python,
    "demo_python_2": scenario_demo_python_2,
    "e": scenario_e,
    "matrix": scenario_matrix,
}
SCENARIOS.update({"matrix_" + case: functools.partial(_matrix_case, case=case) for case in _MATRIX})


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    wanted = argv or ["empty_table"]

    config = build_config()
    print("generated config:", config)
    print("work dir:", _WORK)

    results = {}
    for name in wanted:
        fn = SCENARIOS.get(name)
        if fn is None:
            print("unknown scenario:", name)
            results[name] = 1
            continue
        print("\n======== scenario [%s] ========" % name)
        results[name] = fn(config)

    print("\n======== summary ========")
    overall = 0
    for name, rc in results.items():
        msg = "PASS" if rc == 0 else "FAIL"
        print("  %-20s %s" % (name, msg))
        if rc != 0:
            overall = 1
    return overall


if __name__ == "__main__":
    sys.exit(main())
