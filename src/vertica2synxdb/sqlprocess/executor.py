"""SQL execution primitives, ported from migrate/sqlprocess/SQLExecutor.java.

M6 ported the *execute* primitives — ``execute`` / ``execute_new`` /
``execute_others`` / ``execute_sqls`` / ``get_row_count``. M7a adds the
data-migration helpers it needs: ``get_table_meta`` (read source column metadata
from a DB-API ``cursor.description``), ``get_escape_col_query_str`` (string-column
backslash/newline escaping for the vsql extraction path), ``is_partition_table``
and ``get_partition_column_name`` (target partition probes). M8 adds the
compare-only helpers ``find_last_not_null_str_num_column`` /
``find_last_n_str_num_column`` / ``is_number_class_type`` / ``is_string_class_type``.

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
from ..migrate.schema.meta.table_meta import ColumnMeta, TableMeta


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


def execute_export_rows(ctx: JobContext, location: str, sql: str) -> int:
    """Run a Vertica ``EXPORT`` statement and return its "Rows Exported" count.

    EXPORT TO PARQUET returns a one-row result set (column "Rows Exported"), not an
    update count, so ``cursor.rowcount`` stays -1 and ``execute_new`` cannot report the
    count. The Java original relied on JDBC ``executeUpdate`` returning the export count;
    this fetches it from the result set instead. Returns -1 if no row comes back.
    """
    conn = connection.get_connection_new(ctx, location)
    try:
        cur = conn.cursor()
        result = -1
        log_utility.print_run_info_f("start, execute export sql [%s] \n", sql)
        try:
            cur.execute(sql)
            row = cur.fetchone()
            result = int(row[0]) if row is not None and row[0] is not None else -1
        finally:
            log_utility.print_run_info_f("finish, export sql, rows exported [%d] \n", result)
            cur.close()
        return result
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


def get_table_meta(conn, table_name: str) -> TableMeta:
    """Read a table's column metadata from the source (Java ``getTableMeta``).

    Runs ``select * from <table> where 1=2`` and reads ``cursor.description``:
    each entry gives (name, type_code, ..., null_ok). ``type_code`` is the driver's
    type OID (for the source Vertica, the catalog type OID — see ColumnMeta). The
    Java version used JDBC ``ResultSetMetaData.getColumnTypeName`` for a type-name
    string; DB-API exposes no such name, so ``col_db_type_name`` is left None (the
    class-of-type tests use the OID instead).
    """
    meta_sql = "select * from %s where 1=2; " % table_name
    log_utility.print_run_info_f("getTableMeta, execute sql [%s] \n", meta_sql)

    table_meta = TableMeta(table_name)

    cur = conn.cursor()
    try:
        cur.execute(meta_sql)
        for d in cur.description:
            col_name = d[0]
            col_sql_type = d[1]          # DB-API type_code (Vertica catalog OID)
            null_ok = d[6] if len(d) > 6 else None
            table_meta.add_col_meta(ColumnMeta(col_name, col_sql_type, None, null_ok))
    finally:
        cur.close()

    return table_meta


def get_escape_col_query_str(ctx: JobContext, table_meta: TableMeta) -> str:
    """Build the SELECT column list with string columns backslash/newline-escaped.

    Ported from Java ``getEscapeColQueryStr``. Only string-class columns are wrapped
    (numbers/dates/binary cannot carry ``\\`` or newlines that would corrupt the
    delimited output); non-string columns pass through bare. Used by the vsql
    extraction path (M7c) where the DB, not the tool, writes the file.

    The wrapping SQL text is identical to the Java original — Java and Python share
    the same ``\\\\`` / ``\\n`` string-literal escaping — so the emitted SQL is, e.g.
    ``replace(replace(col, '\\', '\\\\'), E'\\n', E'\\\\n')``.
    """
    do_replace_0x00 = ctx.is_do_replace_0x00()
    replace_0x00to = ctx.get_replace_0x00to()
    do_replace_0x01 = ctx.is_do_replace_0x01()
    replace_0x01to = ctx.get_replace_0x01to()

    cols_meta = table_meta.get_cols_meta()

    col_name_list = ""
    for i, col_meta in enumerate(cols_meta):
        col_name = col_meta.get_col_name()
        if col_meta.is_string_class_type():
            col_name = "replace(replace(%s, '\\', '\\\\\\\\'), E'\\n', E'\\\\\\\\n')" % col_name
            if do_replace_0x00:
                col_name = "replace(%s, CHR(0), '%s')" % (col_name, replace_0x00to)
            if do_replace_0x01:
                col_name = "replace(%s, CHR(1), '%s')" % (col_name, replace_0x01to)
        if i == 0:
            col_name_list = col_name
        else:
            col_name_list += ", " + col_name

    log_utility.print_run_info_f(
        "getEscapeColQueryStr(), table [%s], colNameList [%s]\n",
        table_meta.get_schema_table_name(), col_name_list)
    return col_name_list


def _split_schema_table(table_name: str):
    """Split ``schema.table`` or bare ``table`` (Java ``tableName.split("\\.")``)."""
    parts = table_name.split(".")
    if len(parts) not in (1, 2):
        raise ValueError("invalid tableName: " + table_name)
    return parts


def _target_uses_legacy_partition_catalog(ctx: JobContext) -> bool:
    """True iff the target has the legacy GP ``pg_partition`` catalog.

    Deliberate deviation from Java, which selected the partition-catalog query with
    ``ctx.isV4X()`` (version string contains "Cloudberry" AND "Enterprise"). That
    test was written for the Enterprise product line and is wrong for Apache
    Cloudberry 2.x / SynxDB 4.x (version says "Cloudberry" but not "Enterprise", so isV4X
    is False), which nonetheless uses PG14-native partitioning and has **removed**
    ``pg_partition`` — the legacy query errors there with ``relation "pg_partition"
    does not exist`` (confirmed on the live SynxDB 4.5 target). The catalog's shape
    is a deterministic fact, so we probe it directly instead of inferring it from a
    product-name heuristic: ``pg_partition`` present -> legacy GP (GP6/older Enterprise builds),
    absent -> native (relkind='p' / pg_partitioned_table). This leaves the DDL use of
    ``is_v4x`` untouched (there v4x=False correctly keeps DISTRIBUTED BY) and keeps
    behaviour identical on a true legacy-GP target.
    """
    conn = connection.get_connection(ctx, "dst")
    cur = conn.cursor()
    try:
        cur.execute("select count(*) from pg_class where relname='pg_partition'")
        row = cur.fetchone()
        return row is not None and int(row[0]) >= 1
    finally:
        cur.close()


def is_partition_table(ctx: JobContext, table_name: str) -> bool:
    """True if the target table is partitioned (Java ``isPartitionTable``).

    Native targets use ``pg_class.relkind='p'``; legacy GP uses
    ``pg_partition.parrelid`` — chosen by probing the catalog (see
    ``_target_uses_legacy_partition_catalog``). Always probes the ``dst`` connection.
    """
    parts = _split_schema_table(table_name)
    if len(parts) == 2:
        schema_pred = "n.nspname='%s'" % parts[0].lower()
        rel = parts[1].lower()
    else:
        schema_pred = "n.nspname=current_schema()"
        rel = parts[0].lower()

    if _target_uses_legacy_partition_catalog(ctx):
        sql = ("select count(*) from pg_namespace n, pg_class c, pg_partition p "
               "where %s and c.relname='%s' and c.relnamespace = n.oid and p.parrelid = c.oid"
               % (schema_pred, rel))
    else:
        sql = ("select count(*) from pg_namespace n, pg_class c "
               "where %s and c.relname='%s' and c.relnamespace = n.oid and c.relkind='p' "
               % (schema_pred, rel))

    conn = connection.get_connection(ctx, "dst")
    cur = conn.cursor()
    log_utility.print_run_info_f("execute sql [%s] at [dst] \n", sql)
    try:
        cur.execute(sql)
        row = cur.fetchone()
        count = int(row[0]) if row is not None else -1
    finally:
        cur.close()
    return count >= 1


def get_partition_column_name(ctx: JobContext, table_name: str) -> str:
    """Return the (single, top-level) partition column name, or "" (Java method).

    Limitation (same as Java): one partition level, one partition column. Native
    targets read ``pg_partitioned_table.partattrs[0]``; legacy GP reads
    ``pg_partition.paratts[0]`` — chosen by probing the catalog. ``dst`` connection.
    """
    parts = _split_schema_table(table_name)
    if len(parts) == 2:
        schema_pred = "n.nspname='%s'" % parts[0].lower()
        rel = parts[1].lower()
    else:
        schema_pred = "n.nspname=current_schema()"
        rel = parts[0].lower()

    if _target_uses_legacy_partition_catalog(ctx):
        sql = ("select a.attname from pg_namespace n, pg_class c, pg_partition p, pg_attribute a "
               "where %s and c.relname='%s' and c.relnamespace = n.oid and p.parrelid = c.oid "
               "and a.attrelid=c.oid and a.attnum=p.paratts[0]" % (schema_pred, rel))
    else:
        sql = ("select a.attname from pg_namespace n, pg_class c, pg_partitioned_table p, pg_attribute a "
               "where %s and c.relname='%s' and c.relnamespace = n.oid and p.partrelid = c.oid "
               "and a.attrelid=c.oid and a.attnum=p.partattrs[0] " % (schema_pred, rel))

    conn = connection.get_connection(ctx, "dst")
    cur = conn.cursor()
    log_utility.print_run_info_f("execute sql [%s] at [dst] \n", sql)
    try:
        cur.execute(sql)
        row = cur.fetchone()
        partition_column = row[0] if row is not None and row[0] is not None else ""
    finally:
        cur.close()
    return partition_column


# --------------------------------------------------------------------------- #
# compare-only helpers (M8) — used by migrate.compare.DataComparisonJob        #
# --------------------------------------------------------------------------- #

def find_last_not_null_str_num_column(table_meta: TableMeta) -> str:
    """Return the LAST NOT-NULL string/number column (Java ``findLastNotNullStrNumColumn``).

    **Deliberate deviation from Java — a bug fix, approved by the user 2026-12-11.**
    Despite the ``Last`` in its name, the Java loop walks the columns back-to-front
    but *overwrites* ``foundCol`` on every match, so it actually returns the *first*
    qualifying column, not the last. Its own sibling ``findLastNStrNumColumn`` does it
    correctly (collect then slice), so the two were inconsistent and this was almost
    certainly an accidental bug. A live V25-vs-SynxDB probe confirmed the impact: in
    ``compare-type lastNotNullStrNumColumn`` a data diff that lives in the real last
    column is **silently missed** (false PASS) because the first column is compared
    instead. Fixed by ``break``-ing on the first match found from the end (which *is*
    the last column in table order), matching the method name and the sibling's
    semantics. Returns "" if no column qualifies.
    """
    cols_meta = table_meta.get_cols_meta()
    found_col = ""
    for i in range(len(cols_meta) - 1, -1, -1):
        col_meta = cols_meta[i]
        if col_meta.is_not_nullable() and (
            col_meta.is_number_class_type() or col_meta.is_string_class_type()
        ):
            found_col = col_meta.get_col_name()
            break
    log_utility.print_run_info_f(
        "findLastNotNullStrNumColumn(), table [%s], foundCol [%s]\n",
        table_meta.get_schema_table_name(), found_col)
    return found_col


def find_last_n_str_num_column(table_meta: TableMeta, last_n: int) -> str:
    """Comma-join the last ``last_n`` string/number columns (Java ``findLastNStrNumColumn``).

    Walks columns back-to-front collecting string/number columns, then keeps the
    first ``min(found, last_n)`` of that reversed list — i.e. the last ``last_n``
    qualifying columns in table order, emitted **last-first**. Nullability is not
    considered here (unlike ``find_last_not_null_str_num_column``). "" if none.
    """
    cols_meta = table_meta.get_cols_meta()
    reverse_all_cols: List[str] = []
    for i in range(len(cols_meta) - 1, -1, -1):
        col_meta = cols_meta[i]
        if col_meta.is_number_class_type() or col_meta.is_string_class_type():
            reverse_all_cols.append(col_meta.get_col_name())

    found_cols = ",".join(reverse_all_cols[: min(len(reverse_all_cols), last_n)])
    log_utility.print_run_info_f(
        "findLastNStrNumColumn(), table [%s], foundCols [%s]\n",
        table_meta.get_schema_table_name(), found_cols)
    return found_cols


def is_number_class_type(table_meta: TableMeta, col_name: str) -> bool:
    """True if ``col_name`` is a number-class column (Java ``isNumberClassType``).

    Case-insensitive name match; False if the column is absent.
    """
    for col_meta in table_meta.get_cols_meta():
        if col_meta.get_col_name().lower() == col_name.lower():
            return col_meta.is_number_class_type()
    return False


def is_string_class_type(table_meta: TableMeta, col_name: str) -> bool:
    """True if ``col_name`` is a string-class column (Java ``isStringClassType``).

    Case-insensitive name match; False if the column is absent.
    """
    for col_meta in table_meta.get_cols_meta():
        if col_meta.get_col_name().lower() == col_name.lower():
            return col_meta.is_string_class_type()
    return False
