"""Data comparison job, ported from migrate/compare/DataComparisonJob.java.

Compares aggregate values of selected columns between the source (Vertica) and the
migrated target (SynxDB/Cloudberry) table, one ``--include-table`` at a time, to
sanity-check a data migration. It never reads whole tables: for each table it runs
a single aggregate query (``count`` / ``sum`` / ``avg``) on each side and compares
the one-row result with :func:`utility.data_utility.compare_value` (numeric-aware,
scale-tolerant). The job's boolean result is the AND of every per-table/per-value
comparison; a failure (or an error) on one table is logged and does not stop the run.

``--compare-type`` is a comma list of modes, each delegating to the same engine
(:func:`_compare_specific_column`) with different column/algorithm defaults:

  - ``count``                     -> compare ``count(*)``
  - ``specificColumn``            -> compare ``--compare-column`` with ``--compare-algorithm``
  - ``lastNotNullStrNumColumn``   -> auto-pick the first NOT-NULL str/num column (``$``)
  - ``lastNStrNumColumn``         -> auto-pick the last N str/num columns (``#``)

JDBC -> DB-API mapping (behaviour kept identical to the Java):
  - ``ConnectionPool.getConnectionNew(ctx, "src"/"dst")`` ->
    :func:`connection.get_connection_new`; closed with ``close_connection_new``.
  - ``stmt.executeQuery(sql)`` + first-row ``getString(l)`` -> ``cur.execute`` +
    ``cur.fetchone()`` reading columns ``0..queryResultColNumber-1``. SQL NULL
    (JDBC ``getString`` -> null) maps to Python ``None``; as in Java, a null in the
    compared value raises on the subsequent string join / compare and is caught by
    the per-table handler, yielding a FAIL with an error message (not a silent pass).

The ``getTableMeta`` / ``isPartitionTable`` / ``getPartitionColumnName`` /
``findLast*`` / ``is{Number,String}ClassType`` helpers live in
:mod:`sqlprocess.executor` (M7a/M8); table- and schema-map conversion in
:mod:`sqlprocess.converter` (M5); date flattening/validation in
:mod:`utility.date_utility` (M1).
"""

from typing import List, Optional

from ...common.job import Job
from ...context import JobContext
from ...utility import data_utility, date_utility, log_utility
from ... import connection
from ...sqlprocess import executor
from ...sqlprocess.converter import (
    do_table_map_conversion_one_stmt,
    do_schema_map_conversion_one_stmt,
)


def _format_summary(fmt: str, args) -> str:
    """Apply ``fmt`` to ``args`` the way Java ``String.format`` would here.

    Java's ``String.format`` ignores trailing args beyond the format's specifiers,
    so ``String.format("", a, b, ...)`` returns ``""``. Python's ``"" % (a, b)``
    instead raises ``TypeError``. The templates here use only ``%s`` specifiers, so
    we slice the args to the number of ``%s`` present (0 for the pre-assignment
    empty template, 10 for the real one) — reproducing the lenient Java behaviour so
    the per-table error handler never crashes on a half-built message.
    """
    n = fmt.count("%s")
    if n == 0:
        return fmt
    return fmt % tuple(args[:n])


def _get_user_friendly_name(compare_type: str) -> str:
    """Chinese label for a compare type (Java ``getUserFriendlyName``)."""
    return {
        "compareSpecificColumn": "比较指定列名",
        "compareCount": "比较总行数",
        "compareLastNotNullStrNumColumn": "比较最后几个非空列(默认3)",
        "compareLastNStrNumColumn": "比较最后几个列(默认3)",
    }.get(compare_type, "")


def _read_compare_row_value(cur, query_result_col_number: int) -> str:
    """First result row's columns joined by ``,`` (Java ResultSet first-row read).

    Reads columns ``0..query_result_col_number-1`` of the first row and comma-joins
    their string forms. No row -> "" (Java's ``while(next())`` simply not entered).
    SQL NULL -> the literal string ``"null"``, faithful to Java: ``getString`` on a
    SQL NULL returns Java ``null``, and ``someString + null`` yields the four
    characters ``null``. This matters for an empty table, where aggregates like
    ``sum(length(col))`` are NULL on both sides: both sides join to the identical
    ``"...,null,..."`` string and the comparison PASSES (Python ``str + None`` would
    instead raise ``TypeError`` and wrongly FAIL — the bug this port originally had).
    """
    row = cur.fetchone()
    value = ""
    if row is not None:
        for l in range(query_result_col_number):
            one_value = row[l]
            one_value_str = "null" if one_value is None else str(one_value)
            if value == "":
                value = one_value_str
            else:
                value += "," + one_value_str
    return value


def _compare_specific_column(ctx: JobContext, options: Optional[str]) -> bool:
    """Core compare engine (Java ``compareSpecificColumn``). See module docstring."""
    final_result = True

    include_tables = ctx.get_include_table().strip().split(",")
    stat_column = ctx.get_stat_column()
    data_where_extra_expr_list = ctx.get_data_where_extra_expr_list()

    compare_column = ctx.get_compare_column()
    compare_algorithm = ctx.get_compare_algorithm()

    compare_type = "compareSpecificColumn"
    if options is not None:
        if options.lower() == "comparecount":
            compare_column = "*"
            compare_algorithm = "count"
        elif options.lower() == "comparelastnotnullstrnumcolumn":
            # '$' = last-column indicator (vi: $ = end of line)
            compare_column = "$"
        elif options.lower() == "comparelastnstrnumcolumn":
            compare_column = "#"
        else:
            log_utility.print_run_info_f(
                "compareSpecificColumn() invalid function call with options [%s]", options)
            return False
        compare_type = options
    else:
        log_utility.print_run_info_f("[DataComparison-specificColumn]\n")

    if (compare_column is None) or (compare_column == ""):
        log_utility.print_run_info_f("invalid compareColumn [%s]", compare_column)
        return False

    compare_algorithm_array = compare_algorithm.strip().split(",")

    src_conn = connection.get_connection_new(ctx, "src")
    dest_conn = connection.get_connection_new(ctx, "dst")

    try:
        for include_table in include_tables:
            # Re-read each iteration: stat_column_value is reassigned in the inner loop
            # (Java keeps the fresh getter value for every table for reuse).
            stat_column_value = ctx.get_stat_column_value()

            # table map first, then schema map (Java note: schema-map-first makes the
            # later table map more complicated).
            mapped_table_name = do_table_map_conversion_one_stmt(include_table, ctx)
            target_table_name = do_schema_map_conversion_one_stmt(mapped_table_name, ctx)

            table_is_partitioned = executor.is_partition_table(ctx, target_table_name)
            table_partition_column = executor.get_partition_column_name(ctx, target_table_name)

            log_utility.print_run_info_f(
                "Compare table [%s] -- [%s], source connection [%s:%s/%s], "
                "dest connection [%s:%s/%s] \n",
                include_table, target_table_name,
                ctx.get_source_host(), ctx.get_source_port(), ctx.get_source_db_name(),
                ctx.get_dest_host(), ctx.get_dest_port(), ctx.get_dest_db_name())

            final_compare_column = ""
            src_compare_row_value = ""
            dest_compare_row_value = ""
            msg_english = ""
            msg_chinese = ""

            try:
                table_meta = executor.get_table_meta(src_conn, include_table)

                if stat_column is not None and stat_column != "":
                    if table_meta.get_col_meta(stat_column) is None:
                        err_message = ("Error. Table [%s] does not have specified column [%s]."
                                       % (include_table, stat_column))
                        log_utility.print_run_info_f(err_message)
                        raise ValueError(err_message)

                final_compare_column = compare_column
                if compare_column == "$":
                    found_compare_column = executor.find_last_not_null_str_num_column(table_meta)
                    if (found_compare_column is None) or (found_compare_column == ""):
                        raise ValueError(
                            "Table [%s] does not have not-null column." % include_table)
                    log_utility.print_run_info_f(
                        "table [%s], last not-nullable string/number column is [%s]",
                        include_table, found_compare_column)
                    final_compare_column = found_compare_column
                elif compare_column == "#":
                    found_compare_column = executor.find_last_n_str_num_column(
                        table_meta, int(ctx.get_compare_last_n()))
                    if (found_compare_column is None) or (found_compare_column == ""):
                        raise ValueError(
                            "Table [%s] does not have qualified str/num column." % include_table)
                    log_utility.print_run_info_f(
                        "table [%s], last [%d] string/number column is [%s] \n",
                        include_table, int(ctx.get_compare_last_n()), found_compare_column)
                    final_compare_column = found_compare_column

                compare_column_array = final_compare_column.strip().split(",")

                compute_full_clause = ""
                has_count = False
                query_result_col_number = len(compare_column_array) * len(compare_algorithm_array)

                for compare_column_one_raw in compare_column_array:
                    compare_column_one = compare_column_one_raw.strip()
                    for compare_algorithm_one_raw in compare_algorithm_array:
                        compare_algorithm_one = compare_algorithm_one_raw.strip()
                        if compare_algorithm_one.lower() in ("sum", "avg"):
                            if executor.is_number_class_type(table_meta, compare_column_one):
                                compare_clause = " %s(%s) " % (compare_algorithm_one, compare_column_one)
                            elif executor.is_string_class_type(table_meta, compare_column_one):
                                compare_clause = " %s(length(%s)) " % (compare_algorithm_one, compare_column_one)
                            else:
                                raise ValueError(
                                    "table [%s], column [%s], compute [%s], not computable."
                                    % (include_table, compare_column_one, compare_algorithm_one))
                        elif compare_algorithm_one.lower() == "count":
                            compare_clause = " %s(%s) " % (compare_algorithm_one, compare_column_one)
                            has_count = True
                        else:
                            raise ValueError(
                                "table [%s], column [%s], compute [%s], invalid compute function."
                                % (include_table, compare_column_one, compare_algorithm_one))

                        if compute_full_clause == "":
                            compute_full_clause = compare_clause
                        else:
                            compute_full_clause += ", " + compare_clause

                msg_english = ("job [compare], result [%s], table [%s] -- [%s], statColumn [%s], "
                               "statColumnValue [%s], compareType [%s], column [%s], aggregate [%s], "
                               "source side value [%s], target side value [%s] "
                               "(format: loop column with inside loop aggregate func)")
                msg_chinese = ("任务 [数据校验], 结果 [%s], 模型 [%s] -- [%s], 周期列 [%s], 周期列值 [%s], "
                               "校验方式 [%s], 校验列 [%s], 校验函数 [%s], 源端值 [%s], 目标端值 [%s] "
                               "(顺序：校验列1的每一个校验函数值， 校验列2的每一个校验函数值)")

                if ctx.is_do_total_row_count_if_count_one_column():
                    if has_count and ("*" not in compute_full_clause):
                        if compute_full_clause == "":
                            compute_full_clause = "count(*)"
                        else:
                            compute_full_clause = "count(*), " + compute_full_clause
                        query_result_col_number += 1
                        msg_english = msg_english + " (first one is extra count(*))"
                        msg_chinese = msg_chinese + " (第一个为额外增加的count(*))"
                msg_english = msg_english + ".\n"
                msg_chinese = msg_chinese + ".\n"

                stat_column_value_items_flatten = date_utility.flatten_input_date_string(stat_column_value)
                if stat_column is not None and stat_column != "":
                    date_utility.validate_stat_column_value(stat_column, stat_column_value_items_flatten)

                # No stat column -> add one None placeholder so the loop runs once.
                if stat_column is None:
                    stat_column_value_items_flatten.append(None)

                for stat_column_one_value in stat_column_value_items_flatten:
                    stat_column_value = stat_column_one_value

                    compare_sql_source = "select %s from %s " % (compute_full_clause, include_table)
                    compare_sql_target = ""
                    sub_partition_table_name = ""

                    where_clause_source = ""
                    where_clause_target = ""
                    if stat_column is not None and stat_column != "":
                        where_clause_source = " where ( %s = '%s' ) " % (stat_column, stat_column_value)
                        where_clause_target = " where ( %s = '%s' ) " % (stat_column, stat_column_value)

                        if table_is_partitioned:
                            if table_partition_column.lower() == stat_column.lower():
                                sub_partition_table_name = "%s_1_prt_p_%s" % (target_table_name, stat_column_one_value)
                            else:
                                if stat_column.lower() == "statis_date":
                                    if table_partition_column.lower() == "statis_month":
                                        month_value = stat_column_value[0:6]
                                        where_clause_target += " and (%s = '%s') " % ("statis_month", month_value)
                                        sub_partition_table_name = "%s_1_prt_p_%s" % (target_table_name, month_value)
                                    elif table_partition_column.lower() == "statis_year":
                                        year_value = stat_column_value[0:4]
                                        where_clause_target += " and (%s = '%s') " % ("statis_year", year_value)
                                        sub_partition_table_name = "%s_1_prt_p_%s" % (target_table_name, year_value)

                    if ctx.is_behavior_option_use_child_part_table_name() and sub_partition_table_name != "":
                        compare_sql_target = "select %s from %s " % (compute_full_clause, sub_partition_table_name)
                    else:
                        compare_sql_target = "select %s from %s " % (compute_full_clause, target_table_name)

                    if data_where_extra_expr_list is not None:
                        data_where_extra_expr_whole = ""
                        for one_data_where_extra_expr in data_where_extra_expr_list:
                            if data_where_extra_expr_whole == "":
                                data_where_extra_expr_whole = " ( " + one_data_where_extra_expr + " ) "
                            else:
                                data_where_extra_expr_whole += " and " + " ( " + one_data_where_extra_expr + " ) "

                        if where_clause_source == "":
                            where_clause_source = " where %s " % data_where_extra_expr_whole
                        else:
                            where_clause_source += " and " + data_where_extra_expr_whole

                        if where_clause_target == "":
                            where_clause_target = " where %s " % data_where_extra_expr_whole
                        else:
                            where_clause_target += " and " + data_where_extra_expr_whole

                    compare_sql_source += where_clause_source
                    compare_sql_target += where_clause_target

                    log_utility.print_run_info_f("execute sql [%s] \n", compare_sql_source)
                    src_cur = src_conn.cursor()
                    try:
                        src_cur.execute(compare_sql_source)
                        src_compare_row_value = _read_compare_row_value(src_cur, query_result_col_number)
                    finally:
                        src_cur.close()

                    log_utility.print_run_info_f("execute sql [%s] \n", compare_sql_target)
                    dest_cur = dest_conn.cursor()
                    try:
                        dest_cur.execute(compare_sql_target)
                        dest_compare_row_value = _read_compare_row_value(dest_cur, query_result_col_number)
                    finally:
                        dest_cur.close()

                    compare_result = data_utility.compare_value(
                        src_compare_row_value, dest_compare_row_value, int(ctx.get_compare_scale()))
                    if compare_result:
                        result = "PASS"
                    else:
                        result = "FAIL"
                        final_result = False

                    summary_info = _format_summary(msg_english, (
                        result, include_table, target_table_name, stat_column, stat_column_value,
                        compare_type, final_compare_column, compare_algorithm,
                        src_compare_row_value, dest_compare_row_value))
                    log_utility.print_run_info_f(summary_info)
                    log_utility.print_summary_info_f(summary_info)

                    summary_info = _format_summary(msg_chinese, (
                        result, include_table, target_table_name, stat_column, stat_column_value,
                        _get_user_friendly_name(compare_type), final_compare_column, compare_algorithm,
                        src_compare_row_value, dest_compare_row_value))
                    log_utility.print_run_info_f(summary_info)
                    log_utility.print_summary_info_f(summary_info)

            except Exception as e:
                # Java catches, logs a FAIL summary + error, and continues to next table.
                summary_info = _format_summary(msg_english, (
                    "FAIL", include_table, target_table_name, stat_column, stat_column_value,
                    compare_type, final_compare_column, compare_algorithm,
                    src_compare_row_value, dest_compare_row_value))
                summary_info += "error message [%s]." % str(e)
                summary_info += "\n"
                log_utility.print_run_info_f(summary_info)
                log_utility.print_summary_info_f(summary_info)

                summary_info = _format_summary(msg_chinese, (
                    "FAIL", include_table, target_table_name, stat_column, stat_column_value,
                    _get_user_friendly_name(compare_type), final_compare_column, compare_algorithm,
                    src_compare_row_value, dest_compare_row_value))
                summary_info += "错误消息 [%s]." % str(e)
                log_utility.print_run_info_f(summary_info)
                log_utility.print_summary_info_f(summary_info)

                final_result = False
    finally:
        connection.close_connection_new(src_conn)
        connection.close_connection_new(dest_conn)

    return final_result


def _compare_count(ctx: JobContext) -> bool:
    log_utility.print_run_info_f("[DataComparison-count]\n")
    return _compare_specific_column(ctx, "compareCount")


def _compare_last_not_null_str_num_column(ctx: JobContext) -> bool:
    log_utility.print_run_info_f("[DataComparison-lastNotNullStrNumColumn]\n")
    return _compare_specific_column(ctx, "compareLastNotNullStrNumColumn")


def _compare_last_n_str_num_column(ctx: JobContext) -> bool:
    log_utility.print_run_info_f("[DataComparison-compareLastNStrNumColumn]\n")
    return _compare_specific_column(ctx, "compareLastNStrNumColumn")


class DataComparisonJob(Job):
    """Dispatch over ``--compare-type`` modes (Java ``DataComparisonJob``)."""

    def do_it(self, ctx: JobContext) -> bool:
        log_utility.print_run_info_f("[DataComparison]\n")

        final_result = True
        compare_type_array = ctx.get_compare_type().strip().split(",")

        for compare_type_one in compare_type_array:
            if compare_type_one == "count":
                result = _compare_count(ctx)
            elif compare_type_one == "specificColumn":
                result = _compare_specific_column(ctx, None)
            elif compare_type_one == "lastNotNullStrNumColumn":
                result = _compare_last_not_null_str_num_column(ctx)
            elif compare_type_one == "lastNStrNumColumn":
                result = _compare_last_n_str_num_column(ctx)
            else:
                result = False
                log_utility.print_run_info_f(
                    "Invalid parameter compare-type value: [%s]", ctx.get_compare_type().strip())

            if result is False:
                final_result = False

        return final_result
