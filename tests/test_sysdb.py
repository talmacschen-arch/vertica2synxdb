"""Tests for sysdb, run against a real sqlite system db (real SQL wiring).

These exercise the actual DDL/DML through sqlite3 (dialect == sqlite), so a
regression in the generated SQL fails here rather than only at a live db.
"""

import json
import sqlite3

import pytest

from vertica2synxdb import sysdb
from vertica2synxdb.context import JobContext


def _ctx(tmp_path, use_meta=True, job_id="2026-12-08-120000"):
    c = JobContext()
    c.use_meta_db = use_meta
    c.job_id = job_id
    c.config_file_name = str(tmp_path / "v2h.json")
    c.metadb = {"metadb-type": "sqlite", "metadb-url": str(tmp_path / "meta.db")}
    return c


def test_init_creates_jobs_table(tmp_path):
    c = _ctx(tmp_path)
    sysdb.init(c)
    # verify the table really exists in the sqlite file
    conn = sqlite3.connect(str(tmp_path / "meta.db"))
    try:
        row = conn.execute(
            "select name from sqlite_master where type='table' and name='jobs'"
        ).fetchone()
    finally:
        conn.close()
    assert row is not None and row[0] == "jobs"


def test_add_query_update_round_trip(tmp_path):
    c = _ctx(tmp_path)
    sysdb.init(c)
    sysdb.add_job(c, "op1", "schema", "whsrc", "whdst", "public.t1")

    out = sysdb.query_job(c, "op1", "", "", "", "", "")
    rows = json.loads(out)
    assert len(rows) == 1
    r = rows[0]
    assert r["jobId"] == c.job_id
    assert r["jobOperator"] == "op1"
    assert r["jobType"] == "schema"
    assert r["sourceWarehouse"] == "whsrc"
    assert r["targetWarehouse"] == "whdst"
    assert r["inputModelPython"] == "public.t1"
    assert r["jobExecutionState"] == "inprogress"
    assert r["jobStartDate"] is not None
    assert r["jobEndDate"] is None  # not finished yet

    # finish it
    sysdb.update_job(c, c.job_id, "pass")
    out2 = sysdb.query_job(c, "op1", "", "", "", "", "")
    r2 = json.loads(out2)[0]
    assert r2["jobExecutionState"] == "pass"
    assert r2["jobEndDate"] is not None
    # execution time is a computed integer-seconds value with an "s" suffix
    assert r2["jobExecutionTime"].endswith("s")
    assert r2["jobExecutionTime"][:-1].isdigit()


def test_query_job_filters_by_operator(tmp_path):
    c = _ctx(tmp_path, job_id="j-a")
    sysdb.init(c)
    sysdb.add_job(c, "opA", "schema", "s", "t", "o")
    c.job_id = "j-b"
    sysdb.add_job(c, "opB", "schema", "s", "t", "o")

    only_a = json.loads(sysdb.query_job(c, "opA", "", "", "", "", ""))
    assert [r["jobId"] for r in only_a] == ["j-a"]


def test_get_operator_list(tmp_path):
    c = _ctx(tmp_path, job_id="j1")
    sysdb.init(c)
    sysdb.add_job(c, "op1", "schema", "s", "t", "o")
    c.job_id = "j2"
    sysdb.add_job(c, "op2", "schema", "s", "t", "o")
    c.job_id = "j3"
    sysdb.add_job(c, "op1", "schema", "s", "t", "o")  # duplicate operator

    assert sysdb.get_operator_list(c) == "op1\nop2"


def test_get_job_logfile_path_fallback_for_unknown_job(tmp_path):
    c = _ctx(tmp_path)
    sysdb.init(c)
    result = sysdb.get_job_logfile_path(c, "no-such-job")
    # empty result -> fall back to a path under the config file's directory
    assert result.endswith("internal-error.log")
    assert result.startswith(str(tmp_path))


def test_no_meta_db_is_noop(tmp_path):
    c = _ctx(tmp_path, use_meta=False)
    # none of these may touch a db, and all return the no-op sentinel
    sysdb.init(c)
    assert sysdb.add_job(c, "op", "t", "s", "d", "o") is None
    assert sysdb.update_job(c, "j", "pass") is None
    assert sysdb.query_job(c, "op", "", "", "", "", "") is None
    assert sysdb.get_operator_list(c) is None
    assert sysdb.get_job_logfile_path(c, "j") is None
    # and no sqlite file was created
    assert not (tmp_path / "meta.db").exists()
