"""System-db job tracking, ported from com.hashdata.vt2hd.sysdb.SYSDBCenter.

Records migration jobs in the system db (``jobs`` table). All operations are
no-ops when ``use_meta_db`` is False, matching the Java original.

Dialect handling (the Java code assumed H2/opengauss):
  - ``now()`` and the execution-time computation are emitted per dialect.
    Postgres/opengauss use ``now()`` + ``EXTRACT(EPOCH FROM ...)`` (standard SQL;
    the Java ``timestampdiff`` is MySQL/H2-only and not portable). sqlite uses
    ``CURRENT_TIMESTAMP`` + a ``julianday`` difference.
Deliberate addition: ``init`` creates the ``jobs`` table if absent (idempotent),
so a fresh sqlite/postgres system db works without a manual DDL step.
"""

import json
from typing import Optional

from . import connection
from .context import JobContext
from .utility import log_utility, string_utility

_CREATE_JOBS_TABLE = (
    "create table if not exists jobs ("
    "job_id varchar primary key, job_operator varchar, job_type varchar, "
    "source_warehouse varchar, target_warehouse varchar, object_name varchar, "
    "job_begin_timestamp timestamp, job_end_timestamp timestamp, "
    "job_state varchar, job_logfile_path varchar)"
)


def _now(dialect: str) -> str:
    return "CURRENT_TIMESTAMP" if dialect == connection.DIALECT_SQLITE else "now()"


def _version_sql(dialect: str) -> str:
    return "select sqlite_version();" if dialect == connection.DIALECT_SQLITE else "select version();"


def _exec_time_expr(dialect: str) -> str:
    if dialect == connection.DIALECT_SQLITE:
        return ("CAST((julianday(job_end_timestamp)-julianday(job_begin_timestamp))"
                "*86400 AS INTEGER)")
    return "EXTRACT(EPOCH FROM (job_end_timestamp - job_begin_timestamp))::bigint"


def _execute(conn, sql: str):
    log_utility.print_run_info_f("SYSDBCenter, execute sql [%s] \n", sql)
    cur = conn.cursor()
    cur.execute(sql)
    return cur


def init(ctx: JobContext) -> None:
    if not ctx.use_meta_db:
        log_utility.print_run_info_f("SYSDBCenter, not use metadb, ignore init(). \n")
        return

    dialect = connection.meta_dialect(ctx)
    conn = connection.get_connection_new(ctx, "meta")
    try:
        cur = conn.cursor()
        cur.execute(_CREATE_JOBS_TABLE)
        cur.close()

        cur = _execute(conn, _version_sql(dialect))
        row = cur.fetchone()
        version_str = row[0] if row else ""
        cur.close()
        log_utility.print_run_info_f("SYSDBCenter, version string [%s] \n", version_str)
    finally:
        conn.close()


def add_job(ctx: JobContext, job_operator: str, job_type: str,
            source_warehouse: str, target_warehouse: str, object_name: str) -> None:
    if not ctx.use_meta_db:
        log_utility.print_run_info_f(
            "SYSDBCenter, not use metadb, ignore addJob(%s, %s, %s, %s, %s). \n",
            job_operator, job_type, source_warehouse, target_warehouse, object_name)
        return

    dialect = connection.meta_dialect(ctx)
    conn = connection.get_connection_new(ctx, "meta")
    try:
        job_id = ctx.job_id
        logfile = log_utility.get_run_job_logfile_full_path() or ""
        sql = (
            "insert into jobs (job_id, job_operator, job_type, source_warehouse, "
            "target_warehouse, object_name, job_begin_timestamp, job_state, "
            "job_logfile_path)  values ('%s', '%s', '%s', '%s', '%s', '%s', %s, '%s', '%s');"
            % (job_id, job_operator, job_type, source_warehouse, target_warehouse,
               object_name, _now(dialect), "inprogress", logfile)
        )
        cur = _execute(conn, sql)
        cur.close()
    finally:
        conn.close()


def update_job(ctx: JobContext, job_id: str, job_state: str) -> None:
    if not ctx.use_meta_db:
        log_utility.print_run_info_f(
            "SYSDBCenter, not use metadb, ignore updateJob(%s, %s). \n", job_id, job_state)
        return

    dialect = connection.meta_dialect(ctx)
    conn = connection.get_connection_new(ctx, "meta")
    try:
        sql = ("update jobs set job_end_timestamp = %s, job_state = '%s' where job_id = '%s';"
               % (_now(dialect), job_state, job_id))
        cur = _execute(conn, sql)
        cur.close()
    finally:
        conn.close()


def query_job(ctx: JobContext, job_operator: str, job_type: str,
              source_warehouse: str, target_warehouse: str, object_name: str,
              job_date: str) -> Optional[str]:
    if not ctx.use_meta_db:
        log_utility.print_run_info_f(
            "SYSDBCenter, not use metadb, ignore queryJob(%s, %s, %s, %s, %s, %s). \n",
            job_operator, job_type, source_warehouse, target_warehouse, object_name, job_date)
        return None

    dialect = connection.meta_dialect(ctx)
    conn = connection.get_connection_new(ctx, "meta")
    try:
        if string_utility.is_empty_string(job_date):
            # No date filter: skip the date bounds entirely. The Java original
            # used '0000-01-01'/'9999-01-01' sentinels (fine on H2/MySQL), but
            # PostgreSQL/Cloudberry rejects '0000-01-01' (no year zero) with
            # DatetimeFieldOverflow. Leaving the bounds empty is dialect-portable
            # and preserves the "match all" intent (the is_not_empty_string
            # guards below then drop both clauses).
            job_date_from, job_date_to = "", ""
        else:
            job_date_from, job_date_to = job_date.split("-")[0], job_date.split("-")[1]

        where = []
        if string_utility.is_not_empty_string(job_operator):
            where.append("job_operator = '%s'" % job_operator)
        if string_utility.is_not_empty_string(job_type):
            where.append("job_type = '%s'" % job_type)
        if string_utility.is_not_empty_string(source_warehouse):
            where.append("source_warehouse = '%s'" % source_warehouse)
        if string_utility.is_not_empty_string(target_warehouse):
            where.append("target_warehouse = '%s'" % target_warehouse)
        if string_utility.is_not_empty_string(object_name):
            where.append("object_name = '%s'" % object_name)
        if string_utility.is_not_empty_string(job_date_from):
            where.append("(job_begin_timestamp >= '%s')" % job_date_from)
        if string_utility.is_not_empty_string(job_date_to):
            where.append("(job_begin_timestamp <= '%s')" % job_date_to)

        where_clause = (" where " + " and ".join(where)) if where else ""

        sql = (
            "select job_id, job_operator, job_type, source_warehouse, target_warehouse, "
            "object_name, job_begin_timestamp, job_end_timestamp, %s as execution_time, "
            "job_state from jobs %s order by job_begin_timestamp desc;"
            % (_exec_time_expr(dialect), where_clause)
        )
        cur = _execute(conn, sql)
        rows = cur.fetchall()
        cur.close()

        # keys match the Java JobRunInfo field order (Jackson output contract)
        result = []
        for r in rows:
            result.append({
                "jobOperator": r[1],
                "jobType": r[2],
                "sourceWarehouse": r[3],
                "targetWarehouse": r[4],
                "inputModelPython": r[5],
                "jobStartDate": _to_str(r[6]),
                "jobEndDate": _to_str(r[7]),
                "jobExecutionTime": (str(r[8]) if r[8] is not None else "None") + "s",
                "jobExecutionState": r[9],
                "jobId": r[0],
            })
        return json.dumps(result)
    finally:
        conn.close()


def get_operator_list(ctx: JobContext) -> Optional[str]:
    if not ctx.use_meta_db:
        log_utility.print_run_info_f("SYSDBCenter, not use metadb, ignore getOperatorList(). \n")
        return None
    conn = connection.get_connection_new(ctx, "meta")
    try:
        cur = _execute(conn, "select distinct(job_operator) from jobs order by job_operator;")
        rows = cur.fetchall()
        cur.close()
        return "\n".join(str(r[0]) for r in rows)
    finally:
        conn.close()


def get_job_logfile_path(ctx: JobContext, job_id: str) -> Optional[str]:
    if not ctx.use_meta_db:
        log_utility.print_run_info_f(
            "SYSDBCenter, not use metadb, ignore getJobLogfilePath(%s). \n", job_id)
        return None
    conn = connection.get_connection_new(ctx, "meta")
    try:
        cur = _execute(conn, "select job_logfile_path from jobs where job_id = '%s';" % job_id)
        rows = cur.fetchall()
        cur.close()
        result = "\n".join(str(r[0]) for r in rows)
    finally:
        conn.close()

    if result == "":
        root_config = ctx.config_file_name
        pos = root_config.rfind("/")
        parent_path = root_config[: pos + 1]
        result = parent_path + "/" + "config" + "/" + "internal-error.log"
    return result


def _to_str(v):
    return None if v is None else str(v)
