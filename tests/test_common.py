"""Tests for the common package (JobType, Job, JobRunInfo)."""

import pytest

from vertica2synxdb.common import JobType, Job, JobRunInfo


def test_job_type_members():
    names = {m.name for m in JobType}
    assert names == {
        "SCHEMA_MIGRATION_JOB", "DATA_MIGRATION_JOB",
        "APPLICATION_PYTHON_MIGRATION_JOB", "DATA_COMPARISON_JOB",
        "TESTDATA_JOB", "QUERY_JOB", "TRANSFER_JOB", "UNKNOWN_JOB",
    }


def test_job_is_abstract():
    with pytest.raises(TypeError):
        Job()  # cannot instantiate abstract class

    class MyJob(Job):
        def do_it(self, ctx):
            return True

    assert MyJob().do_it(None) is True


def test_job_run_info():
    jri = JobRunInfo(job_id="001", job_type="data", job_execution_state="pass")
    assert jri.job_id == "001"
    assert jri.job_type == "data"
    assert jri.job_execution_state == "pass"
    assert jri.source_warehouse is None
