"""Logging, ported from com.hashdata.vt2hd.utility.LogUtility.

Writes three logs, mirroring the Java original:
  - run-info log   (``v2h.runinfo.log``, appended)   — every ``print_run_info_f``
  - summary log    (``v2h.summary.log``, appended)   — ``print_summary_info_f``
  - per-job log    (``<job_id>.log`` under job-logs dir, truncated)

Difference from Java (deliberate, to respect the porting dependency order):
``LogUtility.init`` in Java also created the model/data/python/testdata/gpfdist
input-output folders from the JobContext. Those folders are JobContext's concern;
their creation is moved to the context/orchestration layer (M3). ``init`` here
takes only what logging itself needs, so M2 stays self-contained and testable.

If a message is emitted before ``init`` (e.g. from a leaf utility under unit
test), it falls back to the stdlib logger instead of raising — matching the Java
behaviour of treating a logging failure as non-critical.
"""

import logging
import os
import time
from typing import Optional

__all__ = [
    "init",
    "close",
    "print_run_info_f",
    "print_summary_info_f",
    "get_current_date_time",
    "get_current_date_time_single",
    "get_current_date_time_single_short",
    "get_run_job_logfile_full_path",
]

_RUN_LOG_FILE = "v2h.runinfo.log"
_RUN_SUMMARY_FILE = "v2h.summary.log"

_logger = logging.getLogger("vertica2synxdb")

# module-level state mirrors the Java static writers
_writer_run_info = None
_writer_run_summary = None
_writer_run_job = None
_run_job_logfile_full_path: Optional[str] = None
_print_log_to_console = False


def init(log_folder: str, job_logs_dir: str, job_id: str,
         print_log_to_console: bool = False, append: bool = True) -> None:
    """Open the run-info, summary and per-job log writers.

    ``log_folder`` holds the run-info/summary logs; ``job_logs_dir`` holds the
    per-job ``<job_id>.log``. A relative per-job path is resolved against the
    current working directory, matching the Java original.
    """
    global _writer_run_info, _writer_run_summary, _writer_run_job
    global _run_job_logfile_full_path, _print_log_to_console

    from . import file_utility  # local import to avoid import cycle

    file_utility.create_dir_no_log(log_folder)
    file_utility.create_dir_no_log(job_logs_dir)

    mode = "a" if append else "w"
    _writer_run_info = open(os.path.join(log_folder, _RUN_LOG_FILE), mode, encoding="utf-8")
    _writer_run_summary = open(os.path.join(log_folder, _RUN_SUMMARY_FILE), mode, encoding="utf-8")

    path = os.path.join(job_logs_dir, "%s.log" % job_id)
    if not path.startswith("/"):
        path = os.path.join(os.getcwd(), path)
    _run_job_logfile_full_path = path
    _writer_run_job = open(path, "w", encoding="utf-8")

    _print_log_to_console = print_log_to_console


def close() -> None:
    global _writer_run_info, _writer_run_summary, _writer_run_job
    for w in (_writer_run_info, _writer_run_summary, _writer_run_job):
        if w is not None:
            w.close()
    _writer_run_info = None
    _writer_run_summary = None
    _writer_run_job = None


def get_run_job_logfile_full_path() -> Optional[str]:
    return _run_job_logfile_full_path


def _print_run_info(info: str) -> None:
    if _writer_run_info is None:
        # not initialised: non-critical fallback so leaf utilities still work
        _logger.info(info.rstrip("\n"))
        return
    print_line = "%s || %s\n" % (get_current_date_time(), info)
    _writer_run_info.write(print_line)
    if _print_log_to_console:
        import sys
        sys.stdout.write(print_line)
    _writer_run_job.write(print_line)


def print_run_info_f(fmt: str, *args) -> None:
    """printf-style run log line (Java LogUtility.printRunInfoF). Never raises."""
    try:
        message = fmt % args if args else fmt
        _print_run_info(message)
    except Exception:  # non-critical, mirror Java's caught printStackTrace
        _logger.exception("print_run_info_f failed")


def print_summary_info_f(fmt: str, *args) -> None:
    message = fmt % args if args else fmt
    if _writer_run_summary is None:
        _logger.info(message.rstrip("\n"))
        return
    _writer_run_summary.write("%s || %s\n" % (get_current_date_time(), message))


def get_current_date_time() -> str:
    """``yyyy-MM-dd HH:mm:ss z`` (with timezone abbreviation)."""
    return time.strftime("%Y-%m-%d %H:%M:%S %Z")


def get_current_date_time_single() -> str:
    """``yyyy-MM-dd-HH-mm-ss-z``."""
    return time.strftime("%Y-%m-%d-%H-%M-%S-%Z")


def get_current_date_time_single_short() -> str:
    """``yyMMddHHmmss``."""
    return time.strftime("%y%m%d%H%M%S")
