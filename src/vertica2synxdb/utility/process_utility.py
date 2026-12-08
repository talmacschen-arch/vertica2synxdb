"""Subprocess helpers, ported from com.hashdata.vt2hd.utility.ProcessUtility.

Both forms capture **stdout only** (matching Java, which read only
``getInputStream``) and return the collected lines joined with ``\\n``.
``exec_cmd`` takes a single command string (Java ``Runtime.exec(String)`` splits
it on whitespace); ``exec_cmd_way2`` takes an already-split argument list.
"""

import shlex
import subprocess
from typing import List

from . import log_utility

__all__ = ["exec_cmd", "exec_cmd_way2"]


def _run(args: List[str]) -> str:
    proc = subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        universal_newlines=True,
    )
    out = proc.stdout or ""
    # Java read line-by-line and re-appended "\n" to each line, so a trailing
    # newline is always present and the output ends with exactly one "\n" per line.
    lines = out.splitlines()
    return "".join(line + "\n" for line in lines)


def exec_cmd(cmd: str) -> str:
    """Run a command given as one string (whitespace-split, like Runtime.exec)."""
    log_utility.print_run_info_f("execCmd: [%s] \n", cmd)
    return _run(shlex.split(cmd))


def exec_cmd_way2(cmd_args: List[str]) -> str:
    """Run a command given as an argument list (like ProcessBuilder)."""
    log_utility.print_run_info_f("execCmd: [%s] \n", ", ".join(cmd_args))
    return _run(list(cmd_args))
