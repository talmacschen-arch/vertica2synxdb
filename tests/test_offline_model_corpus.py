"""Offline model (DDL) migration regression — byte-exact vs the committed Java
e2e ``input-model-offline`` fixtures.

``--job-type model --mode offline`` reads a Vertica DDL script and rewrites it to
SynxDB DDL without touching any database (int->bigint, ``collate "C"``, the
compression/tablespace clause, ``DROP TABLE IF EXISTS`` / ``CREATE SCHEMA IF NOT
EXISTS``, Vertica projection -> distribution/partition, schema-name mapping,
etc.). The original Java ``test-offline-mode.sh`` runs the same ``tt.sql`` through
seven option combinations and diffs each against a ``.expect``; this reproduces
all seven.

Unlike the python corpus, offline model conversion does not apply the 3694-row
schema-table map, so these are fast and run in the default suite.
"""

import difflib
import os
import shutil

import pytest

from vertica2synxdb.context import JobContext
from vertica2synxdb import cli
from vertica2synxdb.migrate.schema.schema_migration_job import SchemaMigrationJob

_HERE = os.path.dirname(os.path.abspath(__file__))
_FX = os.path.join(_HERE, "fixtures", "java_e2e")
_CONFIG = os.path.join(_FX, "config", "v2h-1.0.0.json")
_INDIR = os.path.join(_FX, "end_to_end_test", "test_scenario_scripts",
                      "input-model-offline")

# (id, extra-args, target-warehouse, expect-filename) — mirrors test-offline-mode.sh
_VARIANTS = [
    ("default", [], "self_test_target", "tt.sql.expect"),
    ("dist_column", ["--table-distribution-column", "yyy"],
     "self_test_target", "tt.sql.dist.column.expect"),
    ("partition_column", ["--table-partition-column", "statis_year"],
     "self_test_target", "tt.sql.partition.column.expect"),
    ("no_partition_column", ["--table-partition-column", "no_partition_column"],
     "self_test_target", "tt.sql.no.partition.column.expect"),
    ("distributed_replicated", ["--table-distribution-column", "DISTRIBUTED_REPLICATED"],
     "self_test_target", "tt.sql.DISTRIBUTED_REPLICATED.column.expect"),
    ("distributed_randomly", ["--table-distribution-column", "DISTRIBUTED_RANDOMLY"],
     "self_test_target", "tt.sql.DISTRIBUTED_RANDOMLY.column.expect"),
    ("no_schema_map", [], "self_test_target_no_schema_map_to_account",
     "tt.sql.no.schema.map.expect"),
]


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@pytest.mark.parametrize("vid,extra,target,expect_name", _VARIANTS,
                         ids=[v[0] for v in _VARIANTS])
def test_offline_model_byte_exact(vid, extra, target, expect_name, tmp_path, monkeypatch):
    work = str(tmp_path)
    in_dir = os.path.join(work, "in")
    os.makedirs(in_dir)
    shutil.copy(os.path.join(_INDIR, "tt.sql"), os.path.join(in_dir, "tt.sql"))
    # the tool does not create the output model dir itself (the Java entrypoint
    # does, in LogUtility.init); create it here.
    os.makedirs(os.path.join(work, "out"))
    monkeypatch.chdir(work)

    args = [
        "--config", _CONFIG,
        "--job-type", "model",
        "--create-schema-if-not-exist", "true",
        "--drop-before-create", "true",
        "--mode", "offline",
        "--input-folder-model", "in",
        "--output-folder-model", "out",
        "--source-warehouse", "self_test_source",
        "--target-warehouse", target,
        "--folder-subdir", "./",
    ] + extra

    ctx = JobContext()
    cli.process(args, ctx)
    ctx.folder_root = work  # isolate output under the tmp work dir

    ok = SchemaMigrationJob().do_it(ctx)
    assert ok is True, "offline model job reported failure for variant %s" % vid

    produced = os.path.join(ctx.get_output_folder_model(), "tt.sql")
    expect = os.path.join(_INDIR, expect_name)
    assert os.path.exists(produced), "variant %s: no output at %s" % (vid, produced)

    got = _read(produced)
    want = _read(expect)
    if got != want:
        diff = "".join(difflib.unified_diff(
            want.splitlines(keepends=True), got.splitlines(keepends=True),
            fromfile="expect", tofile="produced"))
        pytest.fail("offline model variant %s not byte-exact:\n%s" % (vid, diff[:4000]))
