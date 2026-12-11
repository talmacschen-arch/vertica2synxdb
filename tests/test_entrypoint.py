"""Wiring tests for the M10 entrypoint (``vertica2synxdb.__main__``).

These assert the ``JobType`` dispatch in ``run()`` actually reaches each ported
job (not that a job unit works in isolation), and in particular that the python
branch calls ``ctx.verify_and_save_schema_name_map()`` **before**
``ApplicationPythonMigrationJob`` — the schema-table map load that no production
path invoked before M10. They stub the jobs so no DB or filesystem is touched;
``use_meta_db`` defaults to False so the ``sysdb`` bookkeeping no-ops.
"""

import pytest

from vertica2synxdb import __main__ as entry
from vertica2synxdb.context import JobContext

SCHEMA_JOB = "vertica2synxdb.migrate.schema.schema_migration_job.SchemaMigrationJob.do_it"
DATA_JOB = "vertica2synxdb.migrate.data.data_migration_job.DataMigrationJob.do_it"
COMPARE_JOB = "vertica2synxdb.migrate.compare.data_comparison_job.DataComparisonJob.do_it"
PYTHON_JOB = ("vertica2synxdb.migrate.application.python."
              "application_python_migration_job.ApplicationPythonMigrationJob.do_it")


def _ctx(job_type):
    c = JobContext()
    c.job_id = "test-job"
    c.job_type = job_type
    # keep check_version a no-op: no online mode, no dest host
    c.dest_host = None
    c.source_host = None
    return c


def _record(calls, tag, ret=True):
    def fake(self, ctx):
        calls.append(tag)
        return ret
    return fake


def test_python_branch_loads_schema_map_before_running_job(monkeypatch):
    calls = []
    ctx = _ctx("python")
    monkeypatch.setattr(ctx, "verify_and_save_schema_name_map",
                        lambda: calls.append("verify_map"))
    monkeypatch.setattr(PYTHON_JOB, _record(calls, "python_job"))

    assert entry.run(ctx) is True
    # the map MUST be loaded before the job rewrites any SQL
    assert calls == ["verify_map", "python_job"]


def test_schema_branch_dispatches_schema_job(monkeypatch):
    calls = []
    monkeypatch.setattr(SCHEMA_JOB, _record(calls, "schema_job"))
    # other jobs must NOT run for a model-only task
    monkeypatch.setattr(DATA_JOB, _record(calls, "data_job"))
    monkeypatch.setattr(PYTHON_JOB, _record(calls, "python_job"))

    assert entry.run(_ctx("model")) is True
    assert calls == ["schema_job"]


def test_data_branch_runs_migration_then_auto_compare(monkeypatch):
    calls = []
    monkeypatch.setattr(DATA_JOB, _record(calls, "data_job"))
    monkeypatch.setattr(COMPARE_JOB, _record(calls, "compare_job"))

    entry.run(_ctx("data"))
    # Java runs a comparison immediately after a data migration, in that order
    assert calls == ["data_job", "compare_job"]


def test_compare_branch_dispatches_compare_job(monkeypatch):
    calls = []
    monkeypatch.setattr(COMPARE_JOB, _record(calls, "compare_job"))
    monkeypatch.setattr(DATA_JOB, _record(calls, "data_job"))

    entry.run(_ctx("compare"))
    assert calls == ["compare_job"]


def test_multi_job_type_runs_each_present_branch_in_order(monkeypatch):
    calls = []
    monkeypatch.setattr(SCHEMA_JOB, _record(calls, "schema_job"))
    monkeypatch.setattr(DATA_JOB, _record(calls, "data_job"))
    monkeypatch.setattr(COMPARE_JOB, _record(calls, "compare_job"))

    entry.run(_ctx("model,data"))
    # schema first, then data + its automatic compare
    assert calls == ["schema_job", "data_job", "compare_job"]


@pytest.mark.parametrize("job_type", ["testdata", "query", "transfer"])
def test_deferred_jobs_fail_loudly(job_type):
    with pytest.raises(NotImplementedError):
        entry.run(_ctx(job_type))


def test_check_version_skips_db_for_python(monkeypatch):
    # python is offline-only: check_version must not open any connection
    def boom(*a, **k):
        raise AssertionError("check_version opened a DB connection for a python job")
    monkeypatch.setattr("vertica2synxdb.connection.get_connection", boom)
    entry.check_version(_ctx("python"))  # returns without touching the DB


def test_main_returns_1_on_failure(monkeypatch):
    # an exception anywhere in the driver maps to exit code 1, never a crash
    monkeypatch.setattr(entry.cli, "process",
                        lambda argv, ctx: (_ for _ in ()).throw(RuntimeError("boom")))
    assert entry.main(["--whatever"]) == 1
