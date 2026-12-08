"""Logging helpers, ported from com.hashdata.vt2hd.utility.LogUtility.

Phase 1 stub: the Java LogUtility writes run/summary logs to per-job files set
up from JobContext. That full behaviour is deferred to Phase 2. For now these
functions route through the stdlib logger so that leaf utilities (e.g.
DataUtility) can emit their diagnostic messages without pulling in JobContext.

The ``print_run_info_f`` name mirrors the Java ``printRunInfoF`` so ported call
sites stay recognisable; it takes a printf-style format and args.
"""

import logging

_logger = logging.getLogger("vertica2synxdb")

__all__ = ["print_run_info_f", "get_logger"]


def get_logger() -> logging.Logger:
    return _logger


def print_run_info_f(fmt: str, *args) -> None:
    """printf-style run log line (Java LogUtility.printRunInfoF equivalent)."""
    msg = fmt % args if args else fmt
    _logger.info(msg.rstrip("\n"))
