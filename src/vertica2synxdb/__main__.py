"""Command-line entrypoint — port of Java ``Vertica2Hashdata`` (main + doIt +
checkVersion).

M10 wires the top-level driver and the ``JobType`` dispatch chain over the jobs
ported in M5–M9:

* ``SCHEMA_MIGRATION_JOB``            -> ``SchemaMigrationJob``        (M5/M6)
* ``DATA_MIGRATION_JOB``             -> ``DataMigrationJob``          (M7/M8)
  (+ an automatic ``DataComparisonJob`` pass afterwards, as in Java)
* ``DATA_COMPARISON_JOB``            -> ``DataComparisonJob``         (M8)
* ``APPLICATION_PYTHON_MIGRATION_JOB`` -> ``ApplicationPythonMigrationJob`` (M9),
  preceded by ``ctx.verify_and_save_schema_name_map()`` (Java
  ``Vertica2Hashdata.java:283``) — the schema-table map load that, before M10,
  no production path invoked.

The remaining three jobs (``TESTDATA_JOB`` / ``QUERY_JOB`` / ``TRANSFER_JOB``)
are intentionally **not ported yet**: their dispatch branches are present and in
the correct order, but raise ``NotImplementedError`` so a task that asks for one
fails loudly instead of silently doing nothing. They are ported on demand in a
follow-up.

Run with ``python -m vertica2synxdb ...`` or the ``vertica2synxdb`` console
script (both resolve to :func:`main`).
"""

import re
import sys
import traceback
from datetime import datetime

from .context import JobContext
from .common.job_type import JobType
from . import cli
from . import sysdb
from . import connection
from .utility import log_utility
from .utility import message_utility
from .utility import file_utility
from .utility import string_utility

PROGRAM_VERSION = "1.0.0"


def _summary(name, result):
    """job [<name>], overall result [<code>] — to both run-info and summary logs."""
    info = "job [%s], overall result [%s] \n" % (
        name, message_utility.get_run_result_str_code(result))
    log_utility.print_run_info_f(info)
    log_utility.print_summary_info_f(info)


def _summary_cn(label, result):
    """任务 [<label>], 最终结果 [<code>] — the Chinese summary line Java emits."""
    info = "任务 [%s], 最终结果 [%s] \n" % (
        label, message_utility.get_run_result_str_code(result))
    log_utility.print_run_info_f(info)
    log_utility.print_summary_info_f(info)


def check_version(ctx):
    """Port of Java ``checkVersion``.

    Probes the live source/destination ``select version()`` to (a) record the
    server versions, (b) flag a 4.x (Cloudberry/Enterprise) target so downstream
    DDL branches adapt, and (c) refuse a Vertica database wrongly configured as
    the destination (which would cause duplicate insert/delete against the
    source). The python job is offline-only, so it skips this entirely.
    """
    if (ctx.job_type or "").lower() == "python":
        return

    log_utility.print_run_info_f("Check version.\n")

    version_sql = "select version();"

    if (ctx.get_mode() or "").lower() == "online" and ctx.get_source_host():
        src_conn = connection.get_connection(ctx, "src")
        cur = src_conn.cursor()
        cur.execute(version_sql)
        row = cur.fetchone()
        src_version = row[0] if row else ""
        cur.close()
        if src_version:
            log_utility.print_run_info_f(
                "srcVersion: [%s], at [%s:%d/%s]\n", src_version,
                ctx.get_source_host(), int(ctx.get_source_port()), ctx.get_source_db_name())

    job_type = (ctx.job_type or "").lower()
    mode = (ctx.get_mode() or "").lower()

    if ((job_type in ("data", "compare") or (job_type == "model" and mode == "online"))
            and ctx.get_dest_host()):
        dest_conn = connection.get_connection(ctx, "dst")
        cur = dest_conn.cursor()
        cur.execute(version_sql)
        row = cur.fetchone()
        dest_version = row[0] if row else ""
        cur.close()
        if dest_version:
            log_utility.print_run_info_f(
                "dstVersion: [%s], at [%s:%d/%s]\n", dest_version,
                ctx.get_dest_host(), int(ctx.get_dest_port()), ctx.get_dest_db_name())
            # 4x: PostgreSQL 14.4 (Cloudberry Database ...) (HashData Enterprise ...)
            if "Cloudberry" in dest_version and "Enterprise" in dest_version:
                ctx.v4x = True

        if "vertica" in (dest_version or "").lower():
            raise ValueError(
                "attention, destination is Vertica: %s. It should be at source side."
                % dest_version)


def run(ctx):
    """Port of Java ``Vertica2Hashdata.doIt`` — the JobType dispatch chain.

    A task may carry several job types (``--job-type model,data`` etc.); each
    present branch runs in turn, so this is a sequence of independent ``if``
    checks, not a single switch.
    """
    final_result = False

    check_version(ctx)

    if ctx.task_has_job(JobType.SCHEMA_MIGRATION_JOB):
        from .migrate.schema.schema_migration_job import SchemaMigrationJob
        sysdb.add_job(ctx, "user1", "model", ctx.source_warehouse,
                      ctx.target_warehouse, ctx.get_include_table())
        final_result = SchemaMigrationJob().do_it(ctx)
        _summary("model", final_result)
        sysdb.update_job(ctx, ctx.job_id,
                         message_utility.get_run_result_str_code_sysdb(final_result))

    if ctx.task_has_job(JobType.DATA_MIGRATION_JOB):
        from .migrate.data.data_migration_job import DataMigrationJob
        from .migrate.compare.data_comparison_job import DataComparisonJob
        sysdb.add_job(ctx, "user1", "data", ctx.source_warehouse,
                      ctx.target_warehouse, ctx.get_include_table())
        final_result = DataMigrationJob().do_it(ctx)
        _summary("data", final_result)
        sysdb.update_job(ctx, ctx.job_id,
                         message_utility.get_run_result_str_code_sysdb(final_result))

        # Java always runs a data comparison immediately after a data migration.
        log_utility.print_run_info_f(
            "Automatically Data Comparison after Data Migration Done. \n")
        final_result = DataComparisonJob().do_it(ctx)
        _summary("compare", final_result)
        _summary_cn("数据校验", final_result)

    if ctx.task_has_job(JobType.DATA_COMPARISON_JOB):
        from .migrate.compare.data_comparison_job import DataComparisonJob
        sysdb.add_job(ctx, "user1", "compare", ctx.source_warehouse,
                      ctx.target_warehouse, ctx.get_include_table())
        final_result = DataComparisonJob().do_it(ctx)
        _summary("compare", final_result)
        _summary_cn("数据校验", final_result)
        sysdb.update_job(ctx, ctx.job_id,
                         message_utility.get_run_result_str_code_sysdb(final_result))

    if ctx.task_has_job(JobType.APPLICATION_PYTHON_MIGRATION_JOB):
        from .migrate.application.python.application_python_migration_job import (
            ApplicationPythonMigrationJob,
        )
        sysdb.add_job(ctx, "user1", "python", ctx.source_warehouse,
                      ctx.target_warehouse, ctx.get_include_python())
        # Java Vertica2Hashdata.java:283 — load the per-warehouse schema-table
        # name map before the python job rewrites embedded SQL.
        ctx.verify_and_save_schema_name_map()
        final_result = ApplicationPythonMigrationJob().do_it(ctx)
        _summary("python", final_result)
        sysdb.update_job(ctx, ctx.job_id,
                         message_utility.get_run_result_str_code_sysdb(final_result))

    # --- deferred jobs: dispatch placement is faithful; bodies not yet ported ---
    if ctx.task_has_job(JobType.TESTDATA_JOB):
        raise NotImplementedError(
            "TESTDATA_JOB is not ported yet (M10 deferred; port on demand).")

    if ctx.task_has_job(JobType.QUERY_JOB):
        raise NotImplementedError(
            "QUERY_JOB is not ported yet (M10 deferred; port on demand).")

    if ctx.task_has_job(JobType.TRANSFER_JOB):
        raise NotImplementedError(
            "TRANSFER_JOB is not ported yet (M10 deferred; port on demand).")

    connection.close_all_connection()

    return final_result


def init_io_folders(ctx):
    """Create the model/data/python/testdata/gpfdist IO folders from the context.

    Port of the folder-creation block in Java ``LogUtility.init`` (which the
    Python ``log_utility.init`` deliberately dropped — those folders are the
    orchestration layer's concern, see its module docstring). Must run after
    logging is initialised and before any job, so e.g. the data job can start
    gpfdist with ``-l <gpfdist-log-dir>/...`` (gpfdist refuses to create its log
    file if the directory is missing). The commented-out entries below
    (input-python, input-testdata) are commented in the Java original too — kept
    faithful."""
    file_utility.create_dir(ctx.get_input_folder_model())
    file_utility.create_dir(ctx.get_output_folder_model())
    file_utility.create_dir(ctx.get_input_folder_data())
    # file_utility.create_dir(ctx.get_input_folder_python())   # commented in Java
    file_utility.create_dir(ctx.get_output_folder_python())
    # file_utility.create_dir(ctx.get_input_folder_test_data())  # commented in Java
    file_utility.create_dir(ctx.get_output_folder_test_data())
    file_utility.create_dir(ctx.get_gpfdist_log_dir())


def _make_job_id():
    """yyyy-MM-dd-HH-mm-ss-SSS, matching the Java SimpleDateFormat."""
    now = datetime.now()
    return now.strftime("%Y-%m-%d-%H-%M-%S-") + ("%03d" % (now.microsecond // 1000))


def main(argv=None):
    """Port of Java ``Vertica2Hashdata.main``. Returns the process exit code
    (0 success / 1 failure) so it works both as the console-script entry and
    under ``python -m``."""
    if argv is None:
        argv = sys.argv[1:]

    result = False
    log_opened = False
    try:
        ctx = JobContext()
        ctx.job_id = _make_job_id()

        # parameter processing (CmdLineArgs.process)
        cli.process(argv, ctx)

        # Java always inits logging here; guard on a configured log-folder so a
        # minimal config without one falls back to stderr instead of crashing.
        if ctx.log_folder:
            log_utility.init(ctx.get_log_folder(), ctx.get_job_logs_dir(),
                             ctx.job_id, ctx.print_log_to_console)
            log_opened = True
            # Java LogUtility.init also created the model/data/python/testdata/
            # gpfdist IO folders; port that here (orchestration layer).
            init_io_folders(ctx)

        log_utility.print_run_info_f("JOB, START. \n")
        log_utility.print_run_info_f(
            "Welcome to Vertica2Hashdata, version [%s] \n", PROGRAM_VERSION)

        # echo the command line, masking any `pwd <value>` argument
        cmdline = re.sub(r"pwd[ ]+[^\s]+\s", "pwd *** ", " ".join(argv).strip() + " ").rstrip()
        log_utility.print_run_info_f(
            "User execution, command line options \n\t%s\n", cmdline)

        if ctx.is_debug() and ctx.config_file_content:
            log_utility.print_run_info_f(
                "User execution, \n\t config file content \n%s\n",
                re.sub(r'pwd(["]).+,', r'pwd\1 *** ,', ctx.config_file_content))

        if ctx.is_debug():
            log_utility.print_run_info_f("columnDatatypeMap: [%s]", ctx.column_datatype_map)

        log_utility.print_run_info_f("JOB ID [%s] START \n", ctx.job_id)

        job_id_file = ctx.job_id_file
        if string_utility.is_not_empty_string(job_id_file):
            log_utility.print_run_info_f("write job id file [%s]\n", job_id_file)
            with open(job_id_file, "w", encoding="utf-8") as f:
                f.write(ctx.job_id)

        log_utility.print_run_info_f("JOB ID SAVED \n")
        print("JOB ID SAVED ")

        sysdb.init(ctx)

        result = run(ctx)

        log_utility.print_run_info_f("JOB ID [%s] DONE \n", ctx.job_id)
        log_utility.print_run_info_f("JOB, DONE. \n")

    except Exception:
        traceback.print_exc()
        result = False
    finally:
        if log_opened:
            log_utility.close()

    return 0 if result else 1


if __name__ == "__main__":
    sys.exit(main())
