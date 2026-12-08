"""Ported from LogUtility semantics (file writing + date formatters)."""

import re

import pytest

from vertica2synxdb.utility import log_utility as lu


@pytest.fixture
def _reset_log():
    # ensure a clean, closed state before and after each test here
    lu.close()
    yield
    lu.close()


def test_init_writes_three_logs(tmp_path, _reset_log):
    log_folder = str(tmp_path / "log")
    job_logs_dir = str(tmp_path / "log" / "jobs")
    lu.init(log_folder, job_logs_dir, "job001")

    lu.print_run_info_f("hello %s\n", "world")
    lu.print_summary_info_f("summary %d\n", 42)
    job_path = lu.get_run_job_logfile_full_path()
    lu.close()

    import os
    run_info = open(os.path.join(log_folder, "v2h.runinfo.log"), encoding="utf-8").read()
    summary = open(os.path.join(log_folder, "v2h.summary.log"), encoding="utf-8").read()
    job_log = open(job_path, encoding="utf-8").read()

    assert "hello world" in run_info
    assert "hello world" in job_log       # run-info also goes to the per-job log
    assert "summary 42" in summary
    assert "summary 42" not in run_info    # summary is a separate stream
    assert job_path.endswith("job001.log")


def test_fallback_before_init_does_not_raise(_reset_log):
    # no init: must not raise (non-critical fallback to stdlib logger)
    lu.print_run_info_f("before init %s", "ok")


def test_date_formatters():
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}.*", lu.get_current_date_time())
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}.*", lu.get_current_date_time_single())
    assert re.fullmatch(r"\d{12}", lu.get_current_date_time_single_short())
