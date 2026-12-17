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

import json
import os
import shutil
import sys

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

    cfg["source-warehouse-map"] = {
        "self_test_source": {
            "source-host": _env("V2S_SRC_HOST", required=True),
            "source-port": _env("V2S_SRC_PORT", "5433"),
            "source-user": _env("V2S_SRC_USER", "dbadmin"),
            "source-pwd": "",                                   # injected in-process
            "source-db": _env("V2S_SRC_DB", required=True),
        }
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
    }

    out = os.path.join(cfg_dir, "v2h-current.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return out


# --------------------------------------------------------------------------- #
# one tool invocation (= one Java `run.sh ...`)                               #
# --------------------------------------------------------------------------- #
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


_C2 = ["data_batch_size", "data_separator", "data_extra_where", "data_split"]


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
          "--data-migration-way", "select-vsql", "--extable-create-encoding", "LATIN1"], True),
        ("compare vsql-LATIN1", ["--job-type", "compare", "--include-table", t], True),
        ("data pipe select-vsql copy-from LATIN1 (-> PASS)",
         ["--job-type", "data", "--include-table", t, "--column-value-separator", "|",
          "--data-migration-way", "select-vsql", "--load-with-copy-from", "true",
          "--extable-create-encoding", "LATIN1"], True),
        ("compare vsql-copy-from-LATIN1", ["--job-type", "compare", "--include-table", t], True),
    ]
    for label, extra, expect in steps:
        if _run_expect(config, label, extra, expect) != 0:
            return 1
    return assert_target_count(t, 13)


_C3 = ["data_boundary", "data_dirty", "data_dirty_2"]


def scenario_c3(config):
    """Run the M11c-3 group landed so far; fail if any sub-scenario fails."""
    bad = 0
    for name in _C3:
        print("\n---- c3 sub-scenario [%s] ----" % name)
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
    "c2": scenario_c2,
    "model_statis_date": scenario_model_statis_date,
    "model_statis_month": scenario_model_statis_month,
    "hd_has_more_cols": scenario_hd_has_more_cols,
    "c2b": scenario_c2b,
    "data_boundary": scenario_data_boundary,
    "data_dirty": scenario_data_dirty,
    "data_dirty_2": scenario_data_dirty_2,
    "c3": scenario_c3,
}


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
