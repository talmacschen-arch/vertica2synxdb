"""Split a SQL script file into statement blocks.

Ported from com.hashdata.vt2hd.migrate.sqlprocess.SQLScriptReader.

A block ends at a line that (after trimming) starts with ``--`` (a single-line
comment) or ends with ``;``. A trailing ``\\n`` is appended to every source
line, matching the Java original (so writers need not re-add newlines).
"""

from typing import List

from ..context import JobContext
from ..utility import log_utility


def read(file_path: str, ctx: JobContext) -> List[str]:
    """Return the file as a list of SQL statement blocks (each may contain ``\\n``)."""
    stmt_block: List[str] = []
    try:
        with open(file_path, "r") as reader:
            sb: List[str] = []
            for raw in reader:
                line = raw.rstrip("\r\n")  # Java BufferedReader.readLine() drops the terminator
                sb.append(line + "\n")

                trimmed = line.strip()
                if trimmed.startswith("--") or trimmed.endswith(";"):
                    stmt_block.append("".join(sb))
                    sb = []

            if sb:
                stmt_block.append("".join(sb))
    except IOError as e:  # Java printStackTrace()s and returns what it has
        log_utility.print_run_info_f("SQLScriptReader, read error [%s]\n", e)

    if ctx.debug:
        log_utility.print_run_info_f("---- SQLScriptReader ---")
        for i, blk in enumerate(stmt_block):
            log_utility.print_run_info_f("[%d], [%s]\n", i, blk)

    return stmt_block
