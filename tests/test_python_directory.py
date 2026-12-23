"""Byte-exact python-job checks the opt-in corpus does not make.

Three assertions of the original shell scripts that ``test_python_corpus.py``
(always one file, via ``--include-python``) leaves out:

  * ``test-pythons.sh`` — the whole DIRECTORY converted in one run, every script
    diffed against its ``.expect``;
  * ``test-pythons.sh`` — the shared library ``hdPythonFunctions.py`` is linked into
    the output next to the converted scripts;
  * ``test_demo_model_data_compare_python.sh`` — collate"C" switched off by the
    ``--do-add-collateC false`` command-line flag (the corpus covers only the
    per-warehouse config setting, which is separate wiring).

Schema mapping stays ON. To be fast enough to run by default, the map CSVs are
reduced to the rows whose table name occurs in an input script; other rows cannot
match anything. The ``.expect`` files were produced with the full map, so a row
dropped by mistake fails the comparison.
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
_CORPUS = os.path.join(_FX, "scripts", "python_script")
_LIB = "hdPythonFunctions.py"
_SP = "sp_dws_ct_vona_call_day"


def _corpus_scripts():
    """Relative paths of every input script, minus the manual-work one (which
    test-pythons.sh excludes from its diff loop as well)."""
    found = []
    for root, _dirs, files in os.walk(_CORPUS):
        for fn in files:
            if fn.endswith(".py") and "manual" not in fn:
                found.append(os.path.relpath(os.path.join(root, fn), _CORPUS))
    return sorted(found)


_SCRIPTS = _corpus_scripts()


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _prepare(work):
    """Scripts + config under ``work``, with reduced maps and a library file there."""
    shutil.copytree(_CORPUS, os.path.join(work, "python_script"))
    cfg_dir = os.path.join(work, "config")
    shutil.copytree(os.path.join(_FX, "config"), cfg_dir)

    source = "\n".join(_read(os.path.join(_CORPUS, rel)) for rel in _SCRIPTS).lower()
    for fn in os.listdir(cfg_dir):
        if fn.endswith(".csv"):
            path = os.path.join(cfg_dir, fn)
            rows = _read(path).splitlines()
            kept = [r for r in rows[1:] if r.strip() and r.split(",")[2].lower() in source]
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(rows[:1] + kept) + "\n")

    lib = os.path.join(work, "lib", _LIB)
    os.makedirs(os.path.dirname(lib))
    with open(lib, "w", encoding="utf-8") as f:
        f.write("# shared library\n")

    config = os.path.join(cfg_dir, "v2h-1.0.0.json")
    cfg = json.loads(_read(config))
    cfg["python-lib-filepath"] = lib
    with open(config, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return config, lib


def _convert(work, config, extra=()):
    """Run the python job from ``work``; returns the output folder."""
    ctx = JobContext()
    cwd = os.getcwd()
    os.chdir(work)
    try:
        cli.process([
            "--config", config,
            "--job-type", "python",
            "--create-schema-if-not-exist", "true",
            "--input-folder-python", "python_script",
            "--output-folder-python", "out",
            "--source-warehouse", "self_test_source",
            "--target-warehouse", "self_test_target",
            "--folder-subdir", "./",
        ] + list(extra), ctx)
        ctx.folder_root = work  # isolate all output under the tmp work dir
        ctx.verify_and_save_schema_name_map()
        assert ApplicationPythonMigrationJob().do_it(ctx) is True
        return os.path.abspath(ctx.get_output_folder_python())
    finally:
        os.chdir(cwd)


@pytest.fixture(scope="module")
def directory_run(tmp_path_factory):
    """One whole-directory conversion; returns (output folder, library path)."""
    work = str(tmp_path_factory.mktemp("python_directory"))
    config, lib = _prepare(work)
    return _convert(work, config), lib


@pytest.mark.parametrize("rel", _SCRIPTS)
def test_directory_run_is_byte_exact(directory_run, rel):
    out, _lib = directory_run
    assert _read(os.path.join(out, rel)) == _read(os.path.join(_CORPUS, rel + ".expect"))


@pytest.mark.parametrize("subdir", sorted({os.path.dirname(r) for r in _SCRIPTS}))
def test_shared_library_is_linked_beside_scripts(directory_run, subdir):
    out, lib = directory_run
    link = os.path.join(out, subdir, _LIB)
    assert os.path.islink(link)
    assert os.path.realpath(link) == os.path.realpath(lib)


def test_collate_c_disabled_by_command_line_flag(tmp_path):
    work = str(tmp_path)
    config, _lib = _prepare(work)
    out = _convert(work, config, ["--include-python", _SP, "--do-add-collateC", "false"])
    assert _read(os.path.join(out, _SP + ".py")) == _read(
        os.path.join(_CORPUS, _SP + ".py.no.collateC.expect"))
