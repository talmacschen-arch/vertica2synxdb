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

# A session-local scratch workspace (config + run folders). Overridable so the
# caller can point it at the sandbox scratchpad.
_WORK = os.environ.get("V2S_E2E_WORKDIR") or os.path.join("/tmp", "v2s_e2e_m11")


def _env(name, default=None, required=False):
    val = os.environ.get(name, default)
    if required and not val:
        sys.exit("missing required env var %s" % name)
    return val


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
    # MPP target (Lightning/SynxDB4) does not use tablespaces; the Java default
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
    cfg["target-warehouse-map"] = {
        "self_test_target": {
            "dest-host": _env("V2S_DST_HOST", required=True),
            "dest-port": _env("V2S_DST_PORT", "5432"),
            "dest-db": _env("V2S_DST_DB", required=True),
            "dest-user": _env("V2S_DST_USER", "gpadmin"),
            "dest-pwd": "",                                      # injected in-process
            "dest-options": "",
            "schema-name": "",                                  # pass-through
            "do-schema-map-in-script": "false",                 # pass-through
            "folder-subdir": "",
        }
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


SCENARIOS = {
    "empty_table": scenario_empty_table,
    "commu_day": scenario_commu_day,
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
