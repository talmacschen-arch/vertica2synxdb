"""Full python-script corpus regression — byte-exact vs the committed ``.expect``
fixtures produced by the original Java ``vertica2hashdata`` tool.

This is the acceptance oracle for the python migration (M9): the real customer
scripts under ``fixtures/python_corpus/scripts/python_script`` are converted with
the real customer config + the 3694-row schema-table map, and every produced
file must match its ``.expect`` down to the byte. It exercises the whole
embedded-SQL rewrite stack end to end over all modes:

  schema-table mapping on / off, with- and without-getConnection, two-DSN,
  nested subdirectories, the ``sp_*`` stored-procedure script (CREATE TABLE +
  collate"C" + partitioning), the no-collate"C" variant, the
  drop->add/truncate-partition behaviour option, the ``tablename`` subtype, and
  the manual-python passthrough.

**Opt-in.** The 3694-row map is applied per line via dynamic regex, so the
heavier scripts take tens of seconds to minutes each — too slow for the default
unit run. Enable it explicitly:

    V2H_CORPUS=1 pytest tests/test_python_corpus.py -v

The fixtures are committed: the ``dest-pwd`` / ``source-pwd`` / ``metadb-pwd``
values in ``config/v2h-1.0.0.json`` are redacted to ``REDACTED`` (the conversion
is offline and never connects), everything else — scripts, schema-table CSVs,
rules, ``.expect`` outputs — is the real corpus.
"""

import difflib
import os
import shutil

import pytest

from vertica2synxdb.context import JobContext
from vertica2synxdb import cli
from vertica2synxdb.migrate.application.python.application_python_migration_job import (
    ApplicationPythonMigrationJob,
)

_HERE = os.path.dirname(os.path.abspath(__file__))
_FX = os.path.join(_HERE, "fixtures", "python_corpus")
_CONFIG = os.path.join(_FX, "config", "v2h-1.0.0.json")
_SCRIPTS_PARENT = os.path.join(_FX, "scripts")   # chdir here; corpus is ./python_script
_BASE = "python_script"

_S1 = "customer_sample_1_functions"
_S2W = "customer_sample_2_format_without_getConnection"
_S2WG = "customer_sample_2_format_with_getConnection"
_SP = "sp_dws_ct_vona_call_day"
_SUB = "customer_sample_2_format_with_getConnection_at_subdir"
_SUBSUB = "customer_sample_2_format_with_getConnection_at_subsubdir"

# (id, include-python, target-warehouse, extra-args, produced-rel, expect-rel-from-scripts-dir)
_SCENARIOS = [
    ("schema", _S1, "self_test_target", [],
     _S1 + ".py", _BASE + "/" + _S1 + ".py.expect"),
    ("noschema", _S1, "self_test_target_no_schema_map_to_account", [],
     _S1 + ".py", _BASE + "/" + _S1 + ".py.no.schem.table.mapping.expect"),
    ("without_getconn", _S2W, "self_test_target", [],
     _S2W + ".py", _BASE + "/" + _S2W + ".py.expect"),
    ("without_getconn_2dsn", _S2W + "-2DSN", "self_test_target", [],
     _S2W + "-2DSN.py", _BASE + "/" + _S2W + "-2DSN.py.expect"),
    ("with_getconn", _S2WG, "self_test_target", [],
     _S2WG + ".py", _BASE + "/" + _S2WG + ".py.expect"),
    ("subdir", _SUB, "self_test_target", [],
     "dir1/" + _SUB + ".py", _BASE + "/dir1/" + _SUB + ".py.expect"),
    ("subsubdir", _SUBSUB, "self_test_target", [],
     "dir1/dirdir1/" + _SUBSUB + ".py",
     _BASE + "/dir1/dirdir1/" + _SUBSUB + ".py.expect"),
    ("sp_plain", _SP, "self_test_target", [],
     _SP + ".py", _BASE + "/" + _SP + ".py.expect"),
    ("sp_no_collateC", _SP, "self_test_target_no_collateC", [],
     _SP + ".py", _BASE + "/" + _SP + ".py.no.collateC.expect"),
    ("sp_change_drop", _SP, "self_test_target",
     ["--behavior-option-python-conversion-change-drop-partition", "true"],
     _SP + ".py", _BASE + "/" + _SP + ".py.change.drop.partition.expect"),
    ("tablename", _SUBSUB, "self_test_target",
     ["--job-subtype", "tablename", "--debug-tablename", "true"],
     "dir1/dirdir1/" + _SUBSUB + ".py.tablename.list",
     _BASE + "/dir1/dirdir1/" + _SUBSUB + ".py.tablename.list.expect"),
    ("manual", _SP + "-manual_work", "self_test_target", [],
     _SP + "-manual_work.py", _BASE + "/" + _SP + "-manual_work.py.manual.expect"),
]

_RUN = os.environ.get("V2H_CORPUS") == "1"

pytestmark = pytest.mark.skipif(
    not _RUN,
    reason="set V2H_CORPUS=1 to run the full python corpus regression "
           "(slow: real 3694-row schema-table map applied per line)",
)


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@pytest.mark.parametrize(
    "sid,include,target,extra,produced_rel,expect_rel",
    _SCENARIOS, ids=[s[0] for s in _SCENARIOS])
def test_corpus_byte_exact(sid, include, target, extra, produced_rel, expect_rel,
                           tmp_path, monkeypatch):
    # Work entirely inside an isolated tmp dir so nothing is written into the
    # committed fixtures tree. The corpus is copied in; input and output both
    # resolve under here (folder_root is pinned to it below, because the tool
    # re-roots an absolute output path relative to folder_root/folder_subdir).
    work = str(tmp_path)
    shutil.copytree(os.path.join(_SCRIPTS_PARENT, _BASE), os.path.join(work, _BASE))
    monkeypatch.chdir(work)

    extra = list(extra)
    if sid == "manual":
        # the manual-work source is handed to the tool via --manual-python-dir
        manual_dir = os.path.join(work, "manual-python")
        os.makedirs(manual_dir)
        shutil.copy(os.path.join(_BASE, _SP + "-manual_work.py"), manual_dir)
        extra += ["--manual-python-dir", manual_dir]

    args = [
        "--config", _CONFIG,
        "--job-type", "python",
        "--create-schema-if-not-exist", "true",
        "--input-folder-python", _BASE,
        "--output-folder-python", "out",
        "--include-python", include,
        "--source-warehouse", "self_test_source",
        "--target-warehouse", target,
        "--folder-subdir", "./",
    ] + extra

    ctx = JobContext()
    cli.process(args, ctx)
    ctx.folder_root = work  # isolate all output under the tmp work dir
    ctx.verify_and_save_schema_name_map()
    ok = ApplicationPythonMigrationJob().do_it(ctx)
    assert ok is True, "job reported failure for scenario %s" % sid

    produced = os.path.join(ctx.get_output_folder_python(), produced_rel)
    expect = os.path.join(_SCRIPTS_PARENT, expect_rel)  # committed .expect fixture
    assert os.path.exists(produced), "scenario %s: no output at %s" % (sid, produced)

    got = _read(produced)
    want = _read(expect)
    if got != want:
        diff = "".join(difflib.unified_diff(
            want.splitlines(keepends=True), got.splitlines(keepends=True),
            fromfile="expect", tofile="produced"))
        pytest.fail("scenario %s not byte-exact:\n%s" % (sid, diff[:4000]))
