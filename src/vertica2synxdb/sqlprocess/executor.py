"""SQL execution primitives, ported from migrate/sqlprocess/SQLExecutor.java.

M6 ports only the *execute* primitives — ``execute`` / ``execute_new`` /
``execute_others`` / ``execute_sqls`` / ``get_row_count``. The data-migration
helpers (``getTableMeta``, ``isPartitionTable``, ``getPartitionColumnName``,
``findLastN*``, ``getEscapeColQueryStr``) are M7 and are not ported here.

JDBC → DB-API mapping (behaviour kept identical):
  - ``stmt.executeLargeUpdate(sql)`` → ``cur.execute(sql)``; return ``cur.rowcount``
    (DDL yields -1, as JDBC's large-update count is 0/-1 for non-DML).
  - ``stmt.execute(sql)`` (boolean: is the first result a ResultSet?) →
    ``cur.execute(sql)``; return ``cur.description is not None``.
  - ``executeQuery(sql)`` first row / first column as long → ``get_row_count``.

The ``dst`` psycopg2 connection is opened autocommit (see ``connection._open``),
matching JDBC's default auto-commit, so every DDL statement commits as it runs.

Deliberate deviation from Java (documented): ``execute_sqls`` skips statements
that carry no executable SQL — blank/whitespace-only, or comment-only (every
non-blank line starts with ``--``). The convert step legitimately emits empty
strings for dropped objects (projections / KSafe / PK alters), and RawDDL passes
comment lines through for inspection; sending either to a driver raises
"can't execute an empty query". Java relied on the file round trip not producing
such a block; skipping is the deterministic equivalent and never drops real SQL
(an inline trailing ``--`` comment on a code line is not comment-only, so it is
still executed, and servers accept inline ``--`` comments anyway).
"""

from typing import List

from ..context import JobContext
from .. import connection
from ..utility import log_utility, string_utility


def _execute_origin(ctx: JobContext, location: str, conn, sql: str) -> int:
    """Pure execute on an already-open connection (Java ``execute_origin``)."""
    log_utility.print_run_info_f("start, execute sql [%s] \n", sql)
    result = -1
    cur = conn.cursor()
    try:
        cur.execute(sql)
        result = cur.rowcount if cur.rowcount is not None else -1
    finally:
        log_utility.print_run_info_f("finish, execute sql [%s], \n result [%d] \n", sql, result)
        cur.close()
    return result


def execute(ctx: JobContext, location: str, sql: str) -> int:
    """Execute ``sql`` on the pooled ``location`` connection; return row count."""
    conn = connection.get_connection(ctx, location)
    return _execute_origin(ctx, location, conn, sql)


def execute_new(ctx: JobContext, location: str, sql: str) -> int:
    """Execute ``sql`` on a fresh (non-pooled) connection, then close it."""
    conn = connection.get_connection_new(ctx, location)
    try:
        return _execute_origin(ctx, location, conn, sql)
    finally:
        connection.close_connection_new(conn)


def get_row_count(ctx: JobContext, location: str, sql: str) -> int:
    """Run a query and return the first row's first column as an int (-1 if none)."""
    conn = connection.get_connection(ctx, location)
    cur = conn.cursor()
    log_utility.print_run_info_f("execute sql [%s] at [%s] \n", sql, location)
    try:
        cur.execute(sql)
        row = cur.fetchone()
        return int(row[0]) if row is not None and row[0] is not None else -1
    finally:
        cur.close()


def execute_others(ctx: JobContext, location: str, sql: str) -> bool:
    """Execute ``sql``; return True when the first result is a result set.

    Mirrors JDBC ``Statement.execute(sql)`` (true if a ResultSet is available):
    DB-API exposes that as ``cursor.description is not None``.
    """
    conn = connection.get_connection(ctx, location)
    log_utility.print_run_info_f("start, execute sql [%s] \n", sql)
    result = False
    cur = conn.cursor()
    try:
        cur.execute(sql)
        result = cur.description is not None
    finally:
        log_utility.print_run_info_f("finish, execute sql [%s], \n result [%s] \n", sql, result)
        cur.close()
    return result


def _has_no_executable_sql(sql: str) -> bool:
    """True when ``sql`` is blank or comment-only (no statement to run)."""
    if string_utility.is_empty_string(sql):
        return True
    lines = [ln for ln in sql.splitlines() if ln.strip() != ""]
    if not lines:
        return True
    return all(ln.lstrip().startswith("--") for ln in lines)


def execute_sqls(ctx: JobContext, location: str, sqls: List[str]) -> int:
    """Execute a list of statements on one pooled connection; return the last count.

    Blank and comment-only statements are skipped (see the module docstring).
    """
    result = -1
    conn = connection.get_connection(ctx, location)
    for sql in sqls:
        if _has_no_executable_sql(sql):
            log_utility.print_run_info_f("skip non-executable statement [%s]\n", sql.strip()[:40])
            continue
        result = _execute_origin(ctx, location, conn, sql)
    return result
