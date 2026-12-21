"""Python-job negative / filter-behaviour regression (M11e-3).

Two things the byte-exact python corpus (``test_python_corpus.py``) does NOT
exercise, because it always converts ONE file via ``--include-python``:

  * **whole-directory conversion** — no ``--include-python``, so every ``*.py`` in
    the input tree is converted; and
  * the **``--include-python`` filter** — an existing name converts only that file
    (the others are left unproduced), a nonexistent name converts nothing (and the
    job does not crash).

These are the offline half of ``test_negative_scenario.sh`` block D plus the
corpus gap-fill. Like the corpus test, the job is driven in-process through
``ApplicationPythonMigrationJob`` (so the ``folder-root`` output re-rooting is
handled — through the CLI entrypoint an absolute output path is re-rooted and
produces nothing). Unlike the corpus test this is FAST and runs by DEFAULT: it
converts a small two-file input subset, and asserts file PRESENCE only (byte-exact
content is the corpus's job), so the heavy 3694-row map is applied to only a couple
of short scripts.
"""

import json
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
_CONFIG_DIR = os.path.join(_FX, "config")
_CORPUS = os.path.join(_FX, "scripts", "python_script")

# Two light scripts (no heavy sp_* / stored-proc), enough to prove the directory
# walk converts more than one file and that the include filter selects a subset.
_KEEP = "customer_sample_1_functions.py"
_DROP = "customer_sample_2_format_with_getConnection.py"


def _fast_config(dst_dir):
    """Copy the corpus config dir (so the general-config companion ``v2h.json`` and
    ``columns_list`` resolve), then edit the copied ``v2h-1.0.0.json`` to CLEAR the
    heavy 3694-row schema-table map and turn OFF the target's
    ``do-schema-map-in-script``. This test asserts file PRESENCE / filtering, not
    byte-exact content, so no map is needed — and dropping it keeps the per-line
    conversion fast enough to run by default (with the map the corpus test is opt-in).
    Returns the copied config-file path."""
    cfg_dir = os.path.join(dst_dir, "config")
    shutil.copytree(_CONFIG_DIR, cfg_dir)
    out = os.path.join(cfg_dir, "v2h-1.0.0.json")
    with open(out, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["schema-table-name-map-config-file"] = ""
    for wh in cfg.get("target-warehouse-map", {}).values():
        if "do-schema-map-in-script" in wh:
            wh["do-schema-map-in-script"] = "false"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return out


@pytest.fixture
def light_input(tmp_path, monkeypatch):
    """A scratch working dir with a two-file ``pyin`` input subset and a fast
    (no-map) config; cwd is pinned here so the relative input/output paths resolve
    under it (as the corpus does). Returns (work_dir, config_path)."""
    work = str(tmp_path)
    indir = os.path.join(work, "pyin")
    os.makedirs(indir)
    for fn in (_KEEP, _DROP):
        shutil.copy(os.path.join(_CORPUS, fn), indir)
    cfg = _fast_config(work)
    monkeypatch.chdir(work)
    return work, cfg


def _run_python_job(work, config, include=None):
    """Convert the ``pyin`` subset, returning (ok, {produced *.py basenames})."""
    args = [
        "--config", config,
        "--job-type", "python",
        "--create-schema-if-not-exist", "true",
        "--input-folder-python", "pyin",
        "--output-folder-python", "out",
        "--source-warehouse", "self_test_source",
        "--target-warehouse", "self_test_target",
        "--folder-subdir", "./",
    ]
    if include is not None:
        args += ["--include-python", include]
    ctx = JobContext()
    cli.process(args, ctx)
    ctx.folder_root = work                 # isolate output under the tmp work dir
    ctx.verify_and_save_schema_name_map()
    ok = ApplicationPythonMigrationJob().do_it(ctx)
    produced = set()
    out = ctx.get_output_folder_python()
    for root, _dirs, files in os.walk(out):
        for fn in files:
            if fn.endswith(".py"):
                produced.add(fn)
    return ok, produced


def test_directory_mode_converts_every_file(light_input):
    """No --include-python: every *.py in the input tree is converted."""
    work, cfg = light_input
    ok, produced = _run_python_job(work, cfg)
    assert ok is True
    assert _KEEP in produced
    assert _DROP in produced


def test_include_filters_to_the_named_file(light_input):
    """--include-python <existing>: only that file is produced; the other is not."""
    work, cfg = light_input
    ok, produced = _run_python_job(work, cfg, include="customer_sample_1_functions")
    assert ok is True
    assert _KEEP in produced
    assert _DROP not in produced


def test_include_nonexistent_produces_no_script(light_input):
    """--include-python <nonexistent>: graceful — no input script is converted. The
    job returns without raising (the tool signals "nothing matched" cleanly; whether
    that is reported as ok True/False is tool-defined and NOT asserted — the Java
    script ran this step with no rc-check too). The guarantee is the OUTPUT: neither
    input script is produced (the shared library may still be emitted, so assert on
    the input scripts only)."""
    work, cfg = light_input
    _ok, produced = _run_python_job(work, cfg, include="a_python_not_exist")
    assert _KEEP not in produced
    assert _DROP not in produced
