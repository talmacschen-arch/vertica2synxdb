"""Data migration job, ported from migrate/data/DataMigrationJob.java (M7b).

M7b scope = the ONLINE path with the ``select-together`` / ``select-fetch`` read
and the two local-file load paths inside ``load_table_data``:
  - the gpfdist external-table path (start gpfdist, CREATE EXTERNAL TABLE … LOCATION
    'gpfdist://…', INSERT … SELECT), and
  - the ``COPY FROM`` path (psycopg2 ``copy_expert`` streaming each local file).
Deferred to M7c (raise NotImplementedError where reached): ``select-vsql`` read,
the ``hdfs`` EXPORT-TO-PARQUET path, and offline mode.

JDBC → DB-API adaptations (behaviour kept identical):
  - ``ResultSet.getString(col)`` → ``str(value)`` (None stays None); see ``_col_to_str``.
    Type-specific text (bool/bytes/timestamp) is validated on the live run and refined
    only if a mismatch shows — the port stays faithful to "getString → its string".
  - select-together (client-buffered) vs select-fetch (server cursor) is a JDBC
    distinction; vertica_python always streams, so a single streaming loop serves both.
  - ``CopyManager.copyIn(sql, stream)`` → ``cursor.copy_expert(sql, file)`` +
    ``cursor.rowcount``.
  - ``ThreadPoolExecutor`` + ``CountDownLatch`` → ``concurrent.futures`` (one worker
    pool of ``data_parallel_max``; the Java core/max/CallerRunsPolicy nuance collapses
    to a bounded pool — same set of data-split subtasks, same join).
"""

import os
import random
import re
import socket
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor, wait

from ..schema.meta.table_meta import TableMeta  # noqa: F401  (type hint / clarity)
from ...common.job import Job
from ... import connection
from ...sqlprocess import executor, converter
from ...perf.perf_stats import PerfStats
from ...perf.perf_stats_hdfs import PerfStatsHdfs  # noqa: F401  (M7c hdfs path)
from ...utility import (
    log_utility,
    file_utility,
    file_writer_util,
    data_utility,
    date_utility,
    string_utility,
    message_utility,
)

SEP = os.sep


def _col_to_str(value):
    """DB-API analogue of JDBC ``ResultSet.getString`` — None stays None, else str()."""
    if value is None:
        return None
    return str(value)


def _iter_rows(cur):
    """Stream rows one at a time via fetchone (vertica_python Cursor is not iterable)."""
    while True:
        row = cur.fetchone()
        if row is None:
            break
        yield row


class DataMigrationJob(Job):
    def __init__(self) -> None:
        self.class_final_result = True
        self._lock = threading.Lock()

    def _fail_class_result(self) -> None:
        with self._lock:
            self.class_final_result = False

    # ===================================================================== #
    # do_it — top-level orchestration                                       #
    # ===================================================================== #
    def do_it(self, ctx) -> bool:
        log_utility.print_run_info_f("[DataMigration]\n")

        final_result = True

        column_value_separator = ctx.get_column_value_separator()
        include_tables = [t for t in ctx.get_include_table().strip().split(",")]

        stat_column = ctx.get_stat_column()
        stat_row_limit = ctx.get_stat_row_limit()

        data_where_extra_expr_list = ctx.get_data_where_extra_expr_list()
        data_split_column_expr_list = ctx.get_data_split_column_expr_list()

        read_row_count = ctx.get_read_row_count()
        load_batch_count = ctx.get_load_batch_count()

        if ctx.is_use_separate_gpfdist():
            log_utility.print_run_info_f(
                "Use separate gpfdist service, data dir [%s], gpfdist host [%s], gpfdist port [%d] \n",
                ctx.get_separate_gpfdist_data_dir(), ctx.get_separate_gpfdist_host(),
                ctx.get_separate_gpfdist_port())

        if not (ctx.get_mode() or "").lower() == "online":
            # offline mode: load pre-exported local files, no source read. (Java marks
            # this "todo: test"; it needs files already staged under the data dir.)
            if len(include_tables) != 1:
                raise ValueError("Data migration + offline mode, only support one table each time. ")

            total_read_rows = 0
            total_load_rows_from_server_response = 0
            include_table = include_tables[0]

            table_data_dir = ctx.get_input_folder_data() + SEP + include_table
            if ctx.is_use_separate_gpfdist():
                table_data_dir = ctx.get_separate_gpfdist_data_dir() + SEP + include_table

            try:
                total_read_rows = file_utility.count_dir_file_total_lines(table_data_dir)
                log_utility.print_run_info_f(
                    "Table [%s], load total [%d] rows from local file into target. total load [%d] rows, total rows [%d], load percentage [%s]  \n",
                    include_table, total_read_rows, total_read_rows, total_read_rows,
                    data_utility.calculate_percentage_str(total_read_rows, total_read_rows))
                self._clean_before_load_table_data(ctx, include_table, True, None, None)
                total_load_rows_from_server_response = self._load_table_data(
                    ctx, include_table, None, table_data_dir, None, None, None, None, 0)
            except Exception as e:  # noqa: BLE001
                log_utility.print_run_info_f(repr(e) + "\n")
                import traceback
                traceback.print_exc()
                final_result = False
            finally:
                self.write_data_migration_final_result_message(
                    include_table, ctx, total_read_rows, total_read_rows,
                    total_load_rows_from_server_response, None, None, None, 0, None, None)

            return final_result

        # One-time datalake_fdw setup for the online hdfs way, before the (concurrent)
        # per-split threads create their own foreign tables over the shared server.
        if ctx.get_data_migration_way().lower() == "hdfs":
            self._ensure_datalake_fdw_objects(ctx)

        for include_table in include_tables:
            total_read_rows = 0
            total_load_rows = 0
            total_load_rows_from_server_response = 0

            stat_column_value = ""
            data_split_index = -1
            data_split_column_expr_with_value = ""

            try:
                # put here as later stat_column_value's initial value is changed for reuse
                stat_column_value = ctx.get_stat_column_value()

                log_utility.print_run_info_f(
                    "Start Processing (table level), Table [%s]， statColumn [%s], statColumnValue [%s], statRowLimit [%s] \n",
                    include_table, stat_column, stat_column_value, stat_row_limit)

                src_conn = connection.get_connection(ctx, "src")
                table_meta = executor.get_table_meta(src_conn, include_table)

                if stat_column is not None and stat_column != "":
                    if table_meta.get_col_meta(stat_column) is None:
                        err = ("Error. Table [%s] does not have specified column [%s]."
                               % (include_table, stat_column))
                        log_utility.print_run_info_f(err)
                        raise ValueError(err)

                connection.close_connection(ctx, "src")

                # data dir for this table (don't remove at table level — parallel runs on same table)
                table_data_dir = ctx.get_input_folder_data() + SEP + include_table
                if ctx.is_use_separate_gpfdist():
                    table_data_dir = ctx.get_separate_gpfdist_data_dir() + SEP + include_table
                file_utility.create_dir(table_data_dir)

                table_data_dir_hdfs = ctx.get_input_folder_data_hdfs() + SEP + include_table

                log_utility.print_run_info_f(
                    "Retrieve table data [%s]， data would be put under [%s], if using hdfs way, data would be put under [%s]\n",
                    include_table, table_data_dir, table_data_dir_hdfs)

                stat_column_value_items = date_utility.flatten_input_date_string(stat_column_value)
                if stat_column is not None and stat_column != "":
                    date_utility.validate_stat_column_value(stat_column, stat_column_value_items)

                # no stat column -> one None placeholder so the loop handles both cases
                if stat_column is None:
                    stat_column_value_items.append(None)

                for stat_column_one_value in stat_column_value_items:
                    stat_column_value = stat_column_one_value

                    log_utility.print_run_info_f(
                        "Start Processing (table - stat column one value level), Table [%s]， statColumn [%s], statColumnValue [%s], statRowLimit [%s] \n",
                        include_table, stat_column, stat_column_value, stat_row_limit)

                    sub_dir = "%s/%s-%s" % (table_data_dir, stat_column, stat_column_one_value)
                    file_utility.remove_dir(sub_dir)
                    file_utility.create_dir(sub_dir)

                    stat_where = " where ( %s = '%s' ) " % (stat_column, stat_column_value)
                    reverse_stat_where = " where ( %s != '%s' ) " % (stat_column, stat_column_value)

                    where_clause = ""
                    if stat_column is not None and stat_column != "":
                        where_clause = stat_where

                    if data_where_extra_expr_list is not None:
                        whole = ""
                        for one in data_where_extra_expr_list:
                            if whole == "":
                                whole = " ( " + one + " ) "
                            else:
                                whole += " and " + " ( " + one + " ) "
                        if where_clause == "":
                            where_clause = " where %s " % whole
                        else:
                            where_clause += " and " + whole

                    # data split: select c1, c2, count(1) ... group by c1, c2
                    data_split_column_expr_with_value_list = []
                    if data_split_column_expr_list:
                        data_split_column_expr = ", ".join(data_split_column_expr_list)
                        data_distribute_sql = (
                            "select %s, count(1) from %s %s group by %s order by %s"
                            % (data_split_column_expr, include_table, where_clause,
                               data_split_column_expr, data_split_column_expr))

                        log_utility.print_run_info_f("execute sql [%s] at [%s] \n", data_distribute_sql,
                                                     self._src_at(ctx))
                        src_conn = connection.get_connection(ctx, "src")
                        cur = src_conn.cursor()
                        cur.execute(data_distribute_sql)
                        rows = cur.fetchall()
                        cur.close()
                        for row in rows:
                            dscv = ""
                            for j in range(len(data_split_column_expr_list)):
                                col_value = _col_to_str(row[j])
                                if col_value is None:
                                    expr = " (%s is null) " % data_split_column_expr_list[j]
                                else:
                                    expr = " (%s = '%s') " % (data_split_column_expr_list[j], col_value)
                                dscv = expr if j == 0 else dscv + " and " + expr
                            this_split_row_count = _col_to_str(row[len(data_split_column_expr_list)])
                            log_utility.print_run_info_f(
                                "\t Table [%s], statColumn [%s], statColumnValue [%s], dataSplit [%s], this dataSplit rowCount [%s] \n",
                                include_table, stat_column, stat_column_value, dscv, this_split_row_count)
                            data_split_column_expr_with_value_list.append(dscv)

                    if len(data_split_column_expr_with_value_list) == 0:
                        data_split_column_expr_with_value_list.append(None)

                    log_utility.print_run_info_f(
                        "Table [%s], statColumn [%s], statColumnValue [%s], dataSplit total number [%d]. \n",
                        include_table, stat_column, stat_column_value, len(data_split_column_expr_with_value_list))

                    # clean before load (once per stat-column value, before the split pool)
                    self._clean_before_load_table_data(ctx, include_table, True, stat_column, stat_column_value)

                    max_workers = ctx.get_data_parallel_max() if ctx.get_data_parallel_max() > 0 else 1
                    log_utility.print_run_info_f(
                        "Creating thread pool, min (%d), max (%d), for data-split subtasks (%d)",
                        ctx.get_data_parallel_min(), ctx.get_data_parallel_max(),
                        len(data_split_column_expr_with_value_list))

                    futures = []
                    with ThreadPoolExecutor(max_workers=max_workers) as pool:
                        for data_split_index, dscv in enumerate(data_split_column_expr_with_value_list):
                            futures.append(pool.submit(
                                self._split_task, ctx, read_row_count, load_batch_count,
                                include_table, table_meta, stat_column, stat_column_value,
                                stat_row_limit, where_clause, stat_where, reverse_stat_where,
                                column_value_separator, stat_column_one_value, table_data_dir,
                                table_data_dir_hdfs, data_split_index, dscv))
                        wait(futures)

                    if self.class_final_result is False:
                        final_result = False

            except Exception as e:  # noqa: BLE001 — per-table isolation, like Java
                err_msg = "Exception in data migration, Error message: {%s}" % repr(e)
                import traceback
                traceback.print_exc()
                self.write_data_migration_final_result_message(
                    include_table, ctx, total_read_rows, total_load_rows,
                    total_load_rows_from_server_response, stat_column, stat_column_value,
                    stat_row_limit, data_split_index, data_split_column_expr_with_value, err_msg)
                final_result = False
            finally:
                connection.close_connection(ctx, "src")

        return final_result

    def _split_task(self, ctx, read_row_count, load_batch_count, include_table, table_meta,
                    stat_column, stat_column_value, stat_row_limit, where_clause, stat_where,
                    reverse_stat_where, column_value_separator, stat_column_one_value,
                    table_data_dir, table_data_dir_hdfs, data_split_index,
                    data_split_column_expr_with_value) -> None:
        """One data-split subtask body (Java submits this lambda to the pool)."""
        try:
            self.migrate_one_split(
                ctx, read_row_count, load_batch_count, include_table, table_meta,
                stat_column, stat_column_value, stat_row_limit, where_clause,
                stat_where, reverse_stat_where, column_value_separator,
                stat_column_one_value, table_data_dir, table_data_dir_hdfs,
                data_split_index, data_split_column_expr_with_value)
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            self._fail_class_result()

    @staticmethod
    def _src_at(ctx) -> str:
        return "%s:%s/%s" % (ctx.get_source_host(), ctx.get_source_port(), ctx.get_source_db_name())

    # ===================================================================== #
    # migrate_one_split — read one split, write local files, load to target #
    # ===================================================================== #
    def migrate_one_split(self, ctx, read_row_count, load_batch_count, include_table, table_meta,
                          stat_column, stat_column_value, stat_row_limit, where_clause,
                          stat_where, reverse_stat_where, column_value_separator,
                          stat_column_one_value, table_data_dir, table_data_dir_hdfs,
                          data_split_index, data_split_column_expr_with_value) -> None:
        do_replace_0x00 = ctx.is_do_replace_0x00()
        replace_0x00to = ctx.get_replace_0x00to()
        do_replace_0x01 = ctx.is_do_replace_0x01()
        replace_0x01to = ctx.get_replace_0x01to()

        sub_dir = "%s/%s-%s/split-%s" % (table_data_dir, stat_column, stat_column_one_value, data_split_index)
        file_utility.create_dir(sub_dir)

        total_read_rows = 0
        total_load_rows = 0
        total_load_rows_from_server_response = 0
        total_load_rows_size = 0

        src_conn = connection.get_connection_new(ctx, "src")
        cur = src_conn.cursor()

        count_sql = "select count(*) from %s " % include_table
        data_sql = "select * from %s " % include_table
        count_sql += where_clause
        data_sql += where_clause

        data_split_where_clause = ""
        if data_split_column_expr_with_value is not None:
            if "where" in data_sql:
                data_split_where_clause = " and " + data_split_column_expr_with_value
            else:
                data_split_where_clause = " where " + data_split_column_expr_with_value

        data_sample_sql = data_sql + data_split_where_clause + (
            " limit %s " % ctx.get_column_value_separator_auto_adjust_sample_row_limit())

        count_sql += data_split_where_clause
        data_sql += data_split_where_clause

        if stat_row_limit is not None and stat_row_limit != "":
            count_sql += " limit %s " % stat_row_limit
            data_sql += " limit %s " % stat_row_limit

        log_utility.print_run_info_f("execute sql [%s] at [%s] \n", count_sql, self._src_at(ctx))
        cur.execute(count_sql)
        row = cur.fetchone()
        table_query_total_count = int(row[0]) if row else -1
        table_total_count = table_query_total_count

        if stat_row_limit is not None and stat_row_limit != "":
            if table_query_total_count > int(stat_row_limit):
                table_query_total_count = int(stat_row_limit)

        log_utility.print_run_info_f(
            "Table [%s]， statColumn [%s], statColumnValue [%s], dataSplit #(%d) [%s]. total row count [%d], would read row count [%d] \n",
            include_table, stat_column, stat_column_value, data_split_index,
            data_split_column_expr_with_value, table_total_count, table_query_total_count)

        if table_query_total_count == 0:
            # empty: optionally try to get *some* data (reverse the stat predicate)
            if (ctx.get_try_get_data_anyway() is None
                    or ctx.get_try_get_data_anyway().lower() != "true"):
                cur.close()
                connection.close_connection_new(src_conn)
                return
            if ("where" not in count_sql) or (stat_column not in count_sql):
                cur.close()
                connection.close_connection_new(src_conn)
                return
            count_sql = count_sql.replace(stat_where, reverse_stat_where)
            cur.execute(count_sql)
            row = cur.fetchone()
            table_query_total_count = int(row[0]) if row else -1
            table_total_count = table_query_total_count
            if stat_row_limit is not None and stat_row_limit != "":
                if table_query_total_count > int(stat_row_limit):
                    table_query_total_count = int(stat_row_limit)
            if table_query_total_count == 0:
                cur.close()
                connection.close_connection_new(src_conn)
                return
            data_sample_sql = data_sample_sql.replace(stat_where, reverse_stat_where)
            data_sql = data_sql.replace(stat_where, reverse_stat_where)

        if ctx.is_column_value_separator_auto_adjust():
            self._adjust_separator(ctx, include_table, column_value_separator, data_sample_sql, cur)
            column_value_separator = ctx.get_column_value_separator()
        column_value_separator = ctx.get_column_value_separator_for_write()  # x01 -> chr(1)

        cur.close()
        connection.close_connection_new(src_conn)

        way = ctx.get_data_migration_way().lower()
        if way in ("select-together", "select-fetch"):
            self._run_select(ctx, read_row_count, load_batch_count, include_table, table_meta,
                             stat_column, stat_column_value, stat_row_limit, data_sql,
                             count_sql, column_value_separator, stat_column_one_value,
                             table_data_dir, data_split_index, data_split_column_expr_with_value,
                             table_query_total_count, do_replace_0x00, replace_0x00to,
                             do_replace_0x01, replace_0x01to, total_read_rows, total_load_rows,
                             total_load_rows_from_server_response, total_load_rows_size)
        elif way == "select-vsql":
            self._run_vsql(ctx, include_table, table_meta, stat_column, stat_column_value,
                           stat_row_limit, data_sql, count_sql, stat_column_one_value,
                           sub_dir, data_split_index, data_split_column_expr_with_value,
                           table_query_total_count)
        elif way == "hdfs":
            sub_dir_hdfs = "%s/%s-%s/split-%s" % (
                table_data_dir_hdfs, stat_column, stat_column_one_value, data_split_index)
            self._run_hdfs(ctx, include_table, table_meta, stat_column, stat_column_value,
                           stat_row_limit, data_sql, count_sql, sub_dir_hdfs,
                           data_split_index, data_split_column_expr_with_value,
                           table_query_total_count)
        else:
            raise ValueError("Invalid migration way: " + ctx.get_data_migration_way())

    def _run_select(self, ctx, read_row_count, load_batch_count, include_table, table_meta,
                    stat_column, stat_column_value, stat_row_limit, data_sql, count_sql,
                    column_value_separator, stat_column_one_value, table_data_dir,
                    data_split_index, data_split_column_expr_with_value, table_query_total_count,
                    do_replace_0x00, replace_0x00to, do_replace_0x01, replace_0x01to,
                    total_read_rows, total_load_rows, total_load_rows_from_server_response,
                    total_load_rows_size) -> None:
        src_conn = connection.get_connection_new(ctx, "src")
        cur = src_conn.cursor()
        log_utility.print_run_info_f("execute sql [%s] at [%s] \n", data_sql, self._src_at(ctx))
        cur.execute(data_sql)

        description = cur.description
        col_count = len(description)

        col_name_list = ""
        for j in range(col_count):
            col_name = description[j][0]
            col_name_list = col_name if col_name_list == "" else col_name_list + "," + col_name

        row_batch = []
        if ctx.is_column_value_header():
            row_batch.append(col_name_list + "\n")

        current_read_batch_number = 0
        current_load_batch_number = 0
        table_data_sub_dir = "%s/%s-%s/split-%s/loadbatch-%s" % (
            table_data_dir, stat_column, stat_column_one_value, data_split_index, current_load_batch_number)
        file_utility.create_dir(table_data_sub_dir)

        one_read_loop_size = 0
        one_load_loop_size = 0
        perf = PerfStats()
        perf.set_end2end_cur_time()
        perf.set_end2end_row_total_count_cur(0)
        perf.set_end2end_row_total_size_cur(0)

        bypass_escape = (string_utility.is_not_empty_string(ctx.get_perf_debug())
                         and "value-no-escape" in ctx.get_perf_debug())
        just_read = (string_utility.is_not_empty_string(ctx.get_perf_debug())
                     and "just-read" in ctx.get_perf_debug())

        for row in _iter_rows(cur):
            row_data = ""
            first_column = True
            for j in range(col_count):
                col_value = _col_to_str(row[j])
                if col_value is None:
                    col_value = "" if ctx.is_column_value_separator_use_mc() else "\\N"
                else:
                    one_read_loop_size += len(col_value)
                    if not bypass_escape:
                        col_value = self._escape_col_value(col_value)
                if col_value is not None:
                    if do_replace_0x00:
                        col_value = col_value.replace("\u0000", replace_0x00to)
                    if do_replace_0x01:
                        col_value = col_value.replace("\u0001", replace_0x01to)
                if first_column:
                    row_data = col_value if col_value is not None else ""
                    first_column = False
                else:
                    row_data += column_value_separator if col_value is None else column_value_separator + col_value

            row_batch.append(row_data + "\n")
            total_read_rows += 1

            if total_read_rows % read_row_count == 0:
                output_file_path = "%s%s%s-%d.csv" % (
                    table_data_sub_dir, SEP, include_table, current_read_batch_number)
                log_utility.print_run_info_f(
                    "Table [%s], write batch [%d] ([%d] rows) into local file [%s]. total has read rows [%d], total need read rows [%d], read percentage [%s]. \n",
                    include_table, current_read_batch_number, read_row_count, output_file_path,
                    total_read_rows, table_query_total_count,
                    data_utility.calculate_percentage_str(total_read_rows, table_query_total_count))
                if not just_read:
                    file_writer_util.write_to_file(output_file_path, row_batch, False)

                one_load_loop_size += one_read_loop_size
                one_read_loop_size = 0

                row_batch = []
                if ctx.is_column_value_header():
                    row_batch.append(col_name_list + "\n")

                current_read_batch_number += 1

                if current_read_batch_number % load_batch_count == 0:
                    total_load_rows += load_batch_count * read_row_count
                    if just_read:
                        loaded = load_batch_count * read_row_count
                    else:
                        loaded = self._load_table_data(
                            ctx, include_table, col_name_list, table_data_sub_dir, table_meta,
                            count_sql, stat_column, stat_column_value, data_split_index)
                    log_utility.print_run_info_f(
                        "Table [%s], load [%d] batches (total [%d] rows) from local dir [%s] into target. total has load [%d] rows, total need load rows [%d], load percentage [%s]  \n",
                        include_table, load_batch_count, load_batch_count * read_row_count,
                        table_data_sub_dir, total_load_rows, table_query_total_count,
                        data_utility.calculate_percentage_str(total_load_rows, table_query_total_count))
                    total_load_rows_from_server_response += loaded
                    total_load_rows_size += one_load_loop_size
                    one_load_loop_size = 0

                    if ctx.is_do_datadir_cleanup():
                        file_utility.remove_dir(table_data_sub_dir)

                    current_load_batch_number += 1
                    table_data_sub_dir = "%s/%s-%s/split-%s/loadbatch-%s" % (
                        table_data_dir, stat_column, stat_column_one_value, data_split_index,
                        current_load_batch_number)
                    file_utility.create_dir(table_data_sub_dir)

        # flush last partial batch
        if ctx.is_column_value_header():
            last_read_batch_row_count = len(row_batch) - 1
        else:
            last_read_batch_row_count = len(row_batch)

        if last_read_batch_row_count > 0:
            output_file_path = "%s%s%s-%d.csv" % (
                table_data_sub_dir, SEP, include_table, current_read_batch_number)
            log_utility.print_run_info_f(
                "Table [%s], write batch [%d] ([%d] rows) into local file [%s]. total has read rows [%d], total need read rows [%d], read percentage [%s]. \n",
                include_table, current_read_batch_number, last_read_batch_row_count, output_file_path,
                total_read_rows, table_query_total_count,
                data_utility.calculate_percentage_str(total_read_rows, table_query_total_count))
            if not just_read:
                file_writer_util.write_to_file(output_file_path, row_batch, False)

        if last_read_batch_row_count > 0 or (current_read_batch_number % load_batch_count) != 0:
            one_load_loop_size += one_read_loop_size
            total_load_rows_size += one_load_loop_size
            if last_read_batch_row_count > 0:
                last_load_row_count = (current_read_batch_number % load_batch_count) * read_row_count + last_read_batch_row_count
            else:
                last_load_row_count = (current_read_batch_number % load_batch_count) * read_row_count
            total_load_rows += last_load_row_count
            if just_read:
                loaded = last_load_row_count
            else:
                loaded = self._load_table_data(
                    ctx, include_table, col_name_list, table_data_sub_dir, table_meta,
                    count_sql, stat_column, stat_column_value, data_split_index)
            log_utility.print_run_info_f(
                "Table [%s], load remaining local files into target. total has load rows [%d], total need load rows [%d], load percentage [%s]  \n",
                include_table, total_load_rows, table_query_total_count,
                data_utility.calculate_percentage_str(total_load_rows, table_query_total_count))
            total_load_rows_from_server_response += loaded
            if ctx.is_do_datadir_cleanup():
                file_utility.remove_dir(table_data_sub_dir)

        self._do_workaround(ctx, include_table)

        cur.close()
        connection.close_connection_new(src_conn)

        self.write_data_migration_final_result_message(
            include_table, ctx, total_read_rows, total_load_rows,
            total_load_rows_from_server_response, stat_column, stat_column_value,
            stat_row_limit, data_split_index, data_split_column_expr_with_value, None)

    # ===================================================================== #
    # select-vsql read path (M7c): vsql subprocess writes one file, then load #
    # ===================================================================== #
    def _run_vsql(self, ctx, include_table, table_meta, stat_column, stat_column_value,
                  stat_row_limit, data_sql, count_sql, stat_column_one_value, sub_dir,
                  data_split_index, data_split_column_expr_with_value,
                  table_query_total_count) -> None:
        # one batch, one file (batch 0). Escaping is done in SQL (not in Python) via
        # get_escape_col_query_str; vsql writes the file with -o.
        output_file_path = "%s%s%s-%d.csv" % (sub_dir, SEP, include_table, 0)
        escaped_col_data_sql = data_sql.replace(
            "select *", "select %s" % executor.get_escape_col_query_str(ctx, table_meta))
        log_utility.print_run_info_f("dataSQL [%s], escapedColDataSQL [%s]", data_sql, escaped_col_data_sql)

        if ctx.is_column_value_separator_use_x01():
            sep_opt = "-F $'\\%s'" % ctx.get_column_value_separator()  # vsql way has no mc (multi-char) support
        else:
            sep_opt = "-F '%s'" % ctx.get_column_value_separator()

        c_opt = "-C" if ctx.is_vsql_load_balance() else ""  # Java hardcodes -C; see context note
        cmd_full = " %s %s %s %s %s %s %s %s %s %s %s" % (
            "vsql",
            "-h " + str(ctx.get_source_host()),
            "-p " + str(ctx.get_source_port()),
            "-U " + str(ctx.get_source_user()),
            "-w '" + str(ctx.get_source_pwd()) + "'",
            c_opt, "-At", "-P null='\\N'",
            sep_opt,
            "-o '%s' " % output_file_path,
            "-c \" %s \"" % escaped_col_data_sql)

        script_file_path = "%s/%s-%s-%s-%d.sh" % (
            ctx.get_log_folder(), include_table, stat_column, stat_column_one_value, data_split_index)
        log_utility.print_run_info_f("vsql script path [%s] \n content [%s]", script_file_path,
                                     re.sub(r"-w '.*' -C", "-w '***' -C", cmd_full, count=1))
        with open(script_file_path, "w") as f:
            f.write(cmd_full)

        proc = subprocess.Popen(["sh", script_file_path], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        num_stdout_line = 0
        started = True
        last_line = ""
        for line in proc.stdout:
            num_stdout_line += 1
            last_line = line
            log_utility.print_run_info_f("vsql input stream: %s", line)

        no_license = False
        if num_stdout_line == 0:
            for line in proc.stderr:
                started = False
                last_line = line
                log_utility.print_run_info_f("vsql error stream: %s", line)
                low = line.lower()
                if "license" in low or any(
                        m.lower() in low for m in ctx.get_vsql_benign_stderr_markers()):
                    no_license = True
        if (started is False) and no_license:
            started = True

        file_utility.remove_file(script_file_path)

        if not started:
            raise Exception("failed to start vsql, message: " + last_line)

        proc.kill()

        col_names = table_meta.get_col_names()
        loaded = self._load_table_data(ctx, include_table, col_names, sub_dir, table_meta,
                                       count_sql, stat_column, stat_column_value, data_split_index)

        if ctx.is_do_datadir_cleanup():
            log_utility.print_run_info_f(
                "Table [%s], statColumn [%s], statColumnValue [%s], statRowLimit [%s], remove this batch data file dir [%s] \n",
                include_table, stat_column, stat_column_value, stat_row_limit, sub_dir)
            file_utility.remove_dir(sub_dir)

        self.write_data_migration_final_result_message(
            include_table, ctx, table_query_total_count, table_query_total_count, loaded,
            stat_column, stat_column_value, stat_row_limit, data_split_index,
            data_split_column_expr_with_value, None)

    # ===================================================================== #
    # hdfs read path                                                         #
    # ===================================================================== #
    # datalake_fdw object names, shared by every split of a run.
    DATALAKE_FDW_NAME = "v2s_datalake_fdw"
    DATALAKE_SERVER_NAME = "v2s_hdfs_server"

    def _ensure_datalake_fdw_objects(self, ctx) -> None:
        """Idempotently create the datalake_fdw wrapper + server + user mapping on dst.

        The dst reads the exported parquet via a ``datalake_fdw`` foreign table — the
        target Apache Cloudberry / SynxDB 4.x has no ``gphdfs``, only ``datalake_fdw``
        (confirmed live). The wrapper/server/user-mapping are shared by every data
        split, so this runs ONCE before the (concurrent) split threads; per split only
        the uniquely-named foreign table is created/dropped, so there is no race on
        shared objects.

        Server options follow the SynxDB manual §4.7 "Load data from HDFS" (simple
        auth): ``protocol`` / ``hdfs_namenodes`` / ``hdfs_port`` (the HDFS **RPC** port,
        not the webhdfs HTTP port the delete command uses) / ``hdfs_auth_method`` /
        ``hadoop_rpc_protection``. The handler/validator functions are installed by the
        extension in ``public``. The server + user mapping are dropped and recreated so
        the current ctx options take effect.
        """
        conn = connection.get_connection_new(ctx, "dst")
        try:
            cur = conn.cursor()
            try:
                cur.execute("CREATE EXTENSION IF NOT EXISTS datalake_fdw")
                cur.execute("select 1 from pg_foreign_data_wrapper where fdwname=%s",
                            (self.DATALAKE_FDW_NAME,))
                if cur.fetchone() is None:
                    cur.execute(
                        "CREATE FOREIGN DATA WRAPPER %s HANDLER public.datalake_fdw_handler "
                        "VALIDATOR public.datalake_fdw_validator OPTIONS (mpp_execute 'all segments')"
                        % self.DATALAKE_FDW_NAME)
                cur.execute("DROP SERVER IF EXISTS %s CASCADE" % self.DATALAKE_SERVER_NAME)
                cur.execute(
                    "CREATE SERVER %s FOREIGN DATA WRAPPER %s OPTIONS "
                    "(protocol 'hdfs', hdfs_namenodes '%s', hdfs_port '%s', "
                    "hdfs_auth_method '%s', hadoop_rpc_protection '%s', "
                    "data_transfer_protocol '%s')"
                    % (self.DATALAKE_SERVER_NAME, self.DATALAKE_FDW_NAME,
                       ctx.get_hdfs_host(), ctx.get_hdfs_rpc_port(),
                       ctx.get_hdfs_auth_method(), ctx.get_hadoop_rpc_protection(),
                       ctx.get_hdfs_data_transfer_protocol()))
                # the HDFS 'user' is the identity used to READ files; it must own (or be
                # able to read) the 0660 parquet that Vertica EXPORT wrote (see
                # get_hdfs_read_user). The mapping is still FOR the dst DB role.
                cur.execute(
                    "CREATE USER MAPPING FOR %s SERVER %s OPTIONS (user '%s')"
                    % (ctx.get_dest_user(), self.DATALAKE_SERVER_NAME, ctx.get_hdfs_read_user()))
                log_utility.print_run_info_f(
                    "datalake_fdw ready: wrapper [%s], server [%s] -> hdfs_namenodes [%s:%s]\n",
                    self.DATALAKE_FDW_NAME, self.DATALAKE_SERVER_NAME,
                    ctx.get_hdfs_host(), ctx.get_hdfs_rpc_port())
            finally:
                cur.close()
        finally:
            connection.close_connection_new(conn)

    def _run_hdfs(self, ctx, include_table, table_meta, stat_column, stat_column_value,
                  stat_row_limit, data_sql, count_sql, sub_dir_hdfs, data_split_index,
                  data_split_column_expr_with_value, table_query_total_count) -> None:
        hdfs_cluster = ctx.get_hdfs_folder_root_cluster_name()
        if string_utility.is_not_empty_string(hdfs_cluster):
            export_sql = "EXPORT TO PARQUET(directory='hdfs://%s%s') AS %s" % (hdfs_cluster, sub_dir_hdfs, data_sql)
        else:
            export_sql = "EXPORT TO PARQUET(directory='hdfs://%s') AS %s" % (sub_dir_hdfs, data_sql)

        perf = PerfStatsHdfs()
        perf.set_end2end_cur_time()
        perf.set_end2end_row_total_count_cur(0)
        perf.set_export_to_hdfs_file_cur_time()
        perf.set_export_to_hdfs_file_row_total_count(0)

        # EXPORT TO PARQUET returns a "Rows Exported" result set, not an update count,
        # so the count must be fetched (not read from cursor.rowcount, which is -1).
        exported = executor.execute_export_rows(ctx, "src", export_sql)
        if not (exported > 0):
            raise Exception("Execute sql failed, [%s], resultRowCount [%d]" % (export_sql, exported))

        perf.set_export_to_hdfs_file_cur_time()
        perf.set_export_to_hdfs_file_row_total_count(exported)
        perf.set_load_from_hdfs_file_cur_time()
        perf.set_load_from_hdfs_file_row_total_count(0)

        col_names = table_meta.get_col_names()
        loaded = self._load_table_data(ctx, include_table, col_names, sub_dir_hdfs, table_meta,
                                       count_sql, stat_column, stat_column_value, data_split_index)

        perf.set_load_from_hdfs_file_cur_time()
        perf.set_load_from_hdfs_file_row_total_count(loaded)
        perf.set_end2end_cur_time()
        perf.set_end2end_row_total_count_cur(loaded)
        perf.print_stats(table_query_total_count, loaded)

        log_utility.print_run_info_f(
            "Table [%s], statColumn [%s], statColumnValue [%s], statRowLimit [%s], remove this data split file at hdfs [%s] \n",
            include_table, stat_column, stat_column_value, stat_row_limit, sub_dir_hdfs)
        file_utility.generate_hdfs_data_delete_cmd(
            ctx.get_hdfs_host(), ctx.get_hdfs_port(), sub_dir_hdfs,
            ctx.get_hdfs_tabledata_clean_user(), ctx.get_hdfs_tabledata_clean_action())

        self.write_data_migration_final_result_message(
            include_table, ctx, exported, exported, loaded, stat_column, stat_column_value,
            stat_row_limit, data_split_index, data_split_column_expr_with_value, None)

    @staticmethod
    def _escape_col_value(col_value: str) -> str:
        """Port of the per-char escape (newline, \\N, \\., \\) from DataMigrationJob."""
        out = []
        i = 0
        n = len(col_value)
        while i < n:
            c = col_value[i]
            if c == "\n":
                out.append("\\n")
                i += 1
                continue
            if c == "\\":
                if i + 1 < n:
                    nxt = col_value[i + 1]
                    if nxt == "N":
                        out.append("\\\\N")
                        i += 2
                        continue
                    elif nxt == ".":
                        out.append("\\\\.")
                        i += 2
                        continue
                    else:
                        out.append("\\\\")
                        i += 1
                        continue
                else:
                    out.append("\\\\")
                    i += 1
                    continue
            out.append(c)
            i += 1
        return "".join(out)

    # ===================================================================== #
    # adjust_separator                                                      #
    # ===================================================================== #
    def _adjust_separator(self, ctx, include_table, column_value_separator, data_sample_sql, src_cur) -> None:
        if not ctx.is_column_value_separator_auto_adjust():
            return

        potential = ["~", "!", "@", "#", "$", "%", "^", "&", "*", "(", ")", "-", "_", "=",
                     "+", "[", "{", "]", "}", "\\", "|", ";", ":", "<", ".", ">", "/", "?"]

        log_utility.print_run_info_f(
            "Table [%s], check sample [%d] row data, to see if current column value separator [%s] is ok. \n",
            include_table, ctx.get_column_value_separator_auto_adjust_sample_row_limit(), column_value_separator)
        log_utility.print_run_info_f("execute sql [%s] at [%s] \n", data_sample_sql, self._src_at(ctx))
        # The sample is only searched for separators and never written, so a byte that is
        # not valid UTF-8 must not fail the job. JDBC getString replaces it as well.
        src_cur.unicode_error = "replace"
        src_cur.execute(data_sample_sql)
        description = src_cur.description
        col_count = len(description)

        row_batch = []
        for row in src_cur.fetchall():
            row_data = ""
            for j in range(col_count):
                col_value = _col_to_str(row[j])
                if row_data == "":
                    row_data = "" if col_value is None else col_value
                else:
                    # sample data: join with a space, NOT the separator (we test for it)
                    row_data += " " if col_value is None else " " + col_value
            row_batch.append(row_data + "\n")

        need_new = any(column_value_separator in r for r in row_batch)

        this_time = ""
        if need_new:
            for this_time in potential:
                if this_time.lower() == column_value_separator.lower():
                    continue
                need_new = any(this_time in r for r in row_batch)
                if not need_new:
                    break
            if need_new:
                raise Exception("Table [%s], sample row [%s], contains all column value separator [%s]. \n"
                                % (include_table, row_batch, potential))
            log_utility.print_run_info_f("Table [%s], change column value separator from [%s] to [%s]. \n",
                                         include_table, column_value_separator, this_time)
            ctx.set_column_value_separator(this_time)
        else:
            log_utility.print_run_info_f("Table [%s], column value separator [%s] is ok. \n",
                                         include_table, column_value_separator)

    # ===================================================================== #
    # do_workaround (issue-2484: rebuild table via create/insert/rename/drop)#
    # ===================================================================== #
    def _do_workaround(self, ctx, include_table) -> None:
        wl = ctx.get_workaround_list()
        if wl is None or "issue-2484" not in wl.lower():
            return
        log_utility.print_run_info_f("Do workaround [issue-2484] -- start \n")

        mapped = converter.do_table_map_conversion_one_stmt(include_table, ctx)
        target_table_name_a = converter.do_schema_map_conversion_one_stmt(mapped, ctx)

        dot_pos = target_table_name_a.index(".")
        without_schema = target_table_name_a[dot_pos + 1:]
        schema_with_dot = target_table_name_a[:dot_pos + 1]

        last3 = without_schema[-min(3, len(without_schema)):]
        rand_int = random.randint(0, 9999)
        base = "%s_%d" % (last3, rand_int)
        temp_b = base + "_tempB"
        temp_a = base + "_tempA"
        if len(temp_b) > 63:
            temp_b = temp_b[-63:]
        if len(temp_a) > 63:
            temp_a = temp_a[-63:]
        temp_b = schema_with_dot + temp_b
        temp_a = schema_with_dot + temp_a

        import re
        create_sql = "create table %s (like %s including all) %s ;" % (temp_b, target_table_name_a, ctx.get_tablespace_clause())
        insert_sql = "insert into %s select * from %s ;" % (temp_b, target_table_name_a)
        rename_a = "alter table %s rename to %s ;" % (target_table_name_a, re.sub(r"\w+\.", "", temp_a, count=1))
        rename_b = "alter table %s rename to %s ;" % (temp_b, re.sub(r"\w+\.", "", target_table_name_a, count=1))
        drop_a = "drop table %s ;" % temp_a

        executor.execute_sqls(ctx, "dst", [create_sql, insert_sql, rename_a, rename_b, drop_a])
        log_utility.print_run_info_f("Do workaround [issue-2484] -- end \n")

    # ===================================================================== #
    # write final result message                                            #
    # ===================================================================== #
    def write_data_migration_final_result_message(self, include_table, ctx, total_read_rows,
                                                   total_load_rows, total_load_rows_from_server_response,
                                                   stat_column, stat_column_value, stat_row_limit,
                                                   data_split_index, data_split_column_expr_with_value,
                                                   error_message) -> None:
        if (total_read_rows >= 0 and total_read_rows == total_load_rows
                and total_read_rows == total_load_rows_from_server_response):
            data_migration_result = True
        else:
            data_migration_result = False
            self._fail_class_result()

        if string_utility.is_not_empty_string(error_message):
            data_migration_result = False

        info = "job [data], result [%s], table [%s]" % (
            message_utility.get_run_result_str_code(data_migration_result), include_table)
        if stat_column is not None and stat_column != "":
            info += ", statColumn [%s], statColumnValue [%s]" % (stat_column, stat_column_value)
        if stat_row_limit is not None and stat_row_limit != "":
            info += ", statRowLimit [%s]" % stat_row_limit
        info += ", dataSplit #(%d) [%s]" % (data_split_index, data_split_column_expr_with_value)
        info += ", total read [%d] rows, total write [%d] rows, total server message [%d] rows. " % (
            total_read_rows, total_load_rows, total_load_rows_from_server_response)
        if string_utility.is_not_empty_string(error_message):
            info += "error message [%s]." % error_message
        info += "\n"

        log_utility.print_run_info_f(info)
        log_utility.print_summary_info_f(info)

    # ===================================================================== #
    # clean before load                                                     #
    # ===================================================================== #
    def _clean_before_load_table_data(self, ctx, include_table, first_time, stat_column, stat_column_value) -> None:
        mapped = converter.do_table_map_conversion_one_stmt(include_table, ctx)
        target_table_name = converter.do_schema_map_conversion_one_stmt(mapped, ctx)

        if not first_time:
            return

        if ctx.is_truncate_before_load():
            executor.execute(ctx, "dst", "truncate table %s ;" % target_table_name)

        partition_cleaned = False
        table_is_partitioned = executor.is_partition_table(ctx, target_table_name)
        table_partition_column = executor.get_partition_column_name(ctx, target_table_name)

        log_utility.print_run_info_f(
            "cleanBeforeLoadTableData(), includeTable [%s], targetTable [%s], tableIsPartitioned [%s], tablePartitionColumn [%s], statColumn [%s], statColumnValue [%s]. \n",
            include_table, target_table_name, table_is_partitioned, table_partition_column, stat_column, stat_column_value)

        if (ctx.is_clean_partition_before_load() and stat_column is not None and stat_column != ""
                and table_is_partitioned):
            if table_partition_column.lower() == stat_column.lower():
                if ctx.is_behavior_option_data_migration_clean_with_trunc_part():
                    executor.execute_others(ctx, "dst", " select add_partition('%s', '%s') " % (target_table_name, stat_column_value))
                    executor.execute_others(ctx, "dst", " alter table %s truncate partition p_%s " % (target_table_name, stat_column_value))
                else:
                    executor.execute_others(ctx, "dst", " select drop_partition('%s', '%s') " % (target_table_name, stat_column_value))
                partition_cleaned = True
            elif stat_column.lower() == "statis_date":
                if table_partition_column.lower() == "statis_month":
                    executor.execute_others(ctx, "dst", " select add_partition('%s', '%s') " % (target_table_name, stat_column_value[0:6]))
                elif table_partition_column.lower() == "statis_year":
                    executor.execute_others(ctx, "dst", " select add_partition('%s', '%s') " % (target_table_name, stat_column_value[0:4]))

        if ctx.is_delete_before_load():
            if (ctx.is_behavior_option_data_migration_clean_with_trunc_part()
                    and stat_column is not None and stat_column != ""
                    and table_is_partitioned
                    and table_partition_column.lower() == stat_column.lower()
                    and not partition_cleaned):
                executor.execute_others(ctx, "dst", " alter table %s truncate partition p_%s " % (target_table_name, stat_column_value))
                partition_cleaned = True
            else:
                if table_is_partitioned:
                    if not partition_cleaned:
                        sub_partition_table_name = ""
                        where_clause = ""
                        if stat_column is not None and stat_column != "":
                            where_clause += " where ( %s = '%s' )" % (stat_column, stat_column_value)
                            if table_partition_column.lower() == stat_column.lower():
                                sub_partition_table_name = "%s_1_prt_p_%s" % (target_table_name, stat_column_value)
                            elif stat_column.lower() == "statis_date":
                                if table_partition_column.lower() == "statis_month":
                                    where_clause += " and ( %s = '%s' ) " % ("statis_month", stat_column_value[0:6])
                                    sub_partition_table_name = "%s_1_prt_p_%s" % (target_table_name, stat_column_value[0:6])
                                elif table_partition_column.lower() == "statis_year":
                                    where_clause += " and ( %s = '%s' ) " % ("statis_year", stat_column_value[0:4])
                                    sub_partition_table_name = "%s_1_prt_p_%s" % (target_table_name, stat_column_value[0:4])
                        if ctx.is_behavior_option_use_child_part_table_name() and sub_partition_table_name != "":
                            delete_sql = "delete from %s %s" % (sub_partition_table_name, where_clause)
                        else:
                            delete_sql = "delete from %s %s" % (target_table_name, where_clause)
                        executor.execute(ctx, "dst", delete_sql)
                else:
                    delete_sql = "delete from %s " % target_table_name
                    if stat_column is not None and stat_column != "":
                        delete_sql += " where ( %s = '%s' ) " % (stat_column, stat_column_value)
                    executor.execute(ctx, "dst", delete_sql)

    # ===================================================================== #
    # load_table_data — COPY FROM path, or gpfdist external-table path       #
    # ===================================================================== #
    def _load_table_data(self, ctx, include_table, col_name_list, table_data_dir, table_meta,
                         count_sql, stat_column, stat_column_value, data_split_index) -> int:
        column_value_separator = ctx.get_column_value_separator()

        mapped = converter.do_table_map_conversion_one_stmt(include_table, ctx)
        target_table_name = converter.do_schema_map_conversion_one_stmt(mapped, ctx)

        log_utility.print_run_info_f("Load data, table [%s] --> [%s], from directory [%s]. \n",
                                     include_table, target_table_name, table_data_dir)

        if ctx.is_load_with_copy_from() and ctx.get_data_migration_way().lower() != "hdfs":
            return self._load_with_copy_from(ctx, include_table, col_name_list, table_data_dir, target_table_name)

        return self._load_with_gpfdist(ctx, include_table, col_name_list, table_data_dir, table_meta,
                                       count_sql, stat_column_value, data_split_index, target_table_name,
                                       column_value_separator)

    def _load_with_copy_from(self, ctx, include_table, col_name_list, table_data_dir, target_table_name) -> int:
        if ctx.get_data_migration_way().lower() == "select-vsql":
            ctx.set_column_value_header(False)
        header_clause = ", HEADER" if ctx.is_column_value_header() else ""

        if ctx.is_column_value_separator_use_x01():
            delimiter_str = "E'\\%s'" % ctx.get_column_value_separator()
        else:
            delimiter_str = "'%s'" % ctx.get_column_value_separator()

        if col_name_list is not None:
            sql_copy_from = ("COPY %s (%s) FROM STDIN WITH (FORMAT text, DELIMITER %s, NULL '\\N', ENCODING '%s' %s);"
                             % (target_table_name, col_name_list, delimiter_str,
                                ctx.get_extable_create_encoding(), header_clause))
        else:
            sql_copy_from = ("COPY %s FROM STDIN WITH (FORMAT text, DELIMITER %s, NULL '\\N', ENCODING '%s' %s);"
                             % (target_table_name, delimiter_str, ctx.get_extable_create_encoding(), header_clause))

        log_utility.print_run_info_f("Load data, table [%s] --> [%s], from directory [%s], sql [%s]. \n",
                                     include_table, target_table_name, table_data_dir, sql_copy_from)

        dst_conn = connection.get_connection_new(ctx, "dst")
        inserted_row_count_dir = 0
        try:
            for one_file in file_utility.list_files(table_data_dir):
                cur = dst_conn.cursor()
                try:
                    with open(one_file, "rb") as f:
                        cur.copy_expert(sql_copy_from, f)
                    inserted = cur.rowcount
                finally:
                    cur.close()
                inserted_row_count_dir += inserted
                log_utility.print_run_info_f(
                    "Load data, table [%s] --> [%s], from directory [%s], file [%s], rows [%d], total rows from dir so far [%d]. \n",
                    include_table, target_table_name, table_data_dir, one_file, inserted, inserted_row_count_dir)
        finally:
            connection.close_connection_new(dst_conn)

        log_utility.print_run_info_f(
            "Load data, table [%s] --> [%s], from directory [%s], total rows from dir [%d]. \n",
            include_table, target_table_name, table_data_dir, inserted_row_count_dir)
        return inserted_row_count_dir

    def _load_with_gpfdist(self, ctx, include_table, col_name_list, table_data_dir, table_meta,
                           count_sql, stat_column_value, data_split_index, target_table_name,
                           column_value_separator) -> int:
        ext_table_created = False
        sql_drop_ext_table = ""
        gpfdist_process = None
        way = ctx.get_data_migration_way().lower()

        try:
            gpfdist_host_ip = ""
            gpfdist_port = -1
            if ctx.is_use_separate_gpfdist():
                gpfdist_host_ip = ctx.get_separate_gpfdist_host()
                gpfdist_port = ctx.get_separate_gpfdist_port()
            else:
                docker_host_ip = os.environ.get("VT2HD_CONTAINER_HOST_IP")
                if docker_host_ip is not None:
                    local_ip = docker_host_ip
                    log_utility.print_run_info_f("Local IP from env variable VT2HD_CONTAINER_HOST_IP [%s]. \n", local_ip)
                else:
                    local_ip = socket.gethostbyname(socket.gethostname())
                    log_utility.print_run_info_f("Local IP [%s]. \n", local_ip)

                # hdfs way loads via a gphdfs external table, so no local gpfdist is started
                if way in ("select-together", "select-fetch", "select-vsql"):
                    found_port = self._find_available_port_and_start(ctx, table_data_dir)
                    gpfdist_process, gpfdist_port = found_port
                gpfdist_host_ip = local_ip

            ext_table_name = "%s_ext_%s_%s" % (target_table_name, stat_column_value, data_split_index)
            if way == "hdfs":
                # hdfs reads via a datalake_fdw FOREIGN table, not a gpfdist/gphdfs EXTERNAL table
                sql_drop_ext_table = "drop foreign table if exists %s;" % ext_table_name
            else:
                sql_drop_ext_table = "drop external table if exists %s;" % ext_table_name
            executor.execute_new(ctx, "dst", sql_drop_ext_table)

            like_from_table = target_table_name
            sql_create_temp_with_cols = ""
            if col_name_list is not None:
                temp_cols = ("temp_v2h_%s" % target_table_name.replace(".", "_"))[:62]
                sql_create_temp_with_cols = ("drop table if exists %s; select %s into temporary %s from %s where 1=2;"
                                             % (temp_cols, col_name_list, temp_cols, target_table_name))
                like_from_table = temp_cols

            header_clause = "HEADER" if ctx.is_column_value_header() else ""
            if ctx.get_data_migration_way().lower() == "select-vsql":
                # vsql writes tuples-only (-At), so the file has NO header row:
                # force HEADER off here, exactly as Java's gpfdist path does.
                # Without this the external table skips the first DATA row.
                header_clause = ""
                ctx.set_column_value_header(False)
            other_clause = " NULL AS '\\N' "

            separate_rel_path = ""
            separate_ext_path = ""
            if ctx.is_use_separate_gpfdist():
                separate_rel_path = table_data_dir.replace(ctx.get_separate_gpfdist_data_dir(), "")
                if string_utility.is_not_empty_string(ctx.get_separate_gpfdist_ext_table_path()):
                    separate_ext_path = ctx.get_separate_gpfdist_ext_table_path()

            if way == "hdfs":
                # datalake_fdw FOREIGN table over the exported parquet directory. The
                # target Apache Cloudberry / SynxDB 4.x has no gphdfs; it reads HDFS via
                # datalake_fdw (SynxDB manual §4.7 "Load data from HDFS"). The shared
                # wrapper/server/user-mapping were created once in do_it
                # (_ensure_datalake_fdw_objects). filePath wants a leading + trailing
                # slash. compression matches what Vertica EXPORT TO PARQUET wrote (Snappy).
                file_path = "/" + file_utility.no_leading_slash(table_data_dir).rstrip("/") + "/"
                sql_create_ext_table = (
                    "create foreign table %s (like %s) server %s "
                    "options (filePath '%s', format 'parquet', compression '%s', enableCache 'false')"
                    % (ext_table_name, like_from_table, self.DATALAKE_SERVER_NAME,
                       file_path, ctx.get_hdfs_parquet_compression()))
            elif string_utility.is_not_empty_string(ctx.get_external_table_create_options()):
                sql_create_ext_table = ("create external table %s (like %s) location ('gpfdist://%s:%d/%s/%s/*') %s"
                                        % (ext_table_name, like_from_table, gpfdist_host_ip, gpfdist_port,
                                           separate_ext_path, separate_rel_path, ctx.get_external_table_create_options()))
            else:
                sql_create_ext_table = ("create external table %s (like %s) location ('gpfdist://%s:%d/%s/%s/*') "
                                        "FORMAT 'csv' (%s DELIMITER '%s' %s ) ENCODING '%s' ;"
                                        % (ext_table_name, like_from_table, gpfdist_host_ip, gpfdist_port,
                                           separate_ext_path, separate_rel_path, header_clause,
                                           column_value_separator, other_clause, ctx.get_extable_create_encoding()))

            full_sql = "%s;%s;" % (sql_create_temp_with_cols, sql_create_ext_table)
            executor.execute_new(ctx, "dst", full_sql)
            ext_table_created = True

            row_count_sql = count_sql.replace(include_table, target_table_name)
            row_count_before = -1
            if ctx.is_check_rowcount_after_insert():
                row_count_before = executor.get_row_count(ctx, "dst", row_count_sql)

            if col_name_list is not None:
                insert_sql = "insert into %s (%s) select * from %s;" % (target_table_name, col_name_list, ext_table_name)
            else:
                insert_sql = "insert into %s select * from %s;" % (target_table_name, ext_table_name)

            inserted_row_count = executor.execute_new(ctx, "dst", insert_sql)
            if not (inserted_row_count > 0):
                raise Exception("Error, no row inserted, abnormal. Execute sql failed, [%s], resultRowCount [%d]"
                                % (insert_sql, inserted_row_count))

            if ctx.is_check_rowcount_after_insert():
                row_count_after = executor.get_row_count(ctx, "dst", row_count_sql)
                if (row_count_before + inserted_row_count) != row_count_after:
                    raise Exception(
                        "Unexpected issue (row count does not match after insert), table [%s], (before + inserted) [%d + %d] = [%d] != [%d] (after) \n"
                        % (target_table_name, row_count_before, inserted_row_count,
                           row_count_before + inserted_row_count, row_count_after))

            return inserted_row_count
        finally:
            if gpfdist_process is not None:
                log_utility.print_run_info_f("kill gpfdist.\n")
                gpfdist_process.kill()
            if ext_table_created:
                executor.execute_new(ctx, "dst", sql_drop_ext_table)

    # ===================================================================== #
    # gpfdist process management                                            #
    # ===================================================================== #
    @staticmethod
    def _find_free_port() -> int:
        start_port, last_port = 20000, 20100
        for _ in range(1000):
            try_port = start_port + random.randint(0, last_port - start_port)
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            # As Java's ServerSocket and gpfdist do: a port in TIME_WAIT is free.
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("", try_port))
                s.close()
                return try_port
            except OSError:
                s.close()
        return -1

    def _find_available_port_and_start(self, ctx, table_data_dir):
        """Find a free port in [20000,20100] and start gpfdist on it (Java inline loop)."""
        for start_try in range(1, 11):
            found_port = self._find_free_port()
            if found_port < 0:
                raise Exception("FAIL, find available port. Pls check env if something wrong.")
            log_utility.print_run_info_f("SUCCESS, find available port [%d]. \n", found_port)
            try:
                log = "%s/gpfdist.%s.%d.log" % (
                    os.path.abspath(ctx.get_gpfdist_log_dir()),
                    log_utility.get_current_date_time_single(), found_port)
                proc = self.start_gpf_dists(table_data_dir, found_port, log, ctx.get_gpfdist_extra_options())
                try:
                    file_utility.set_file_permission(log)
                except Exception:  # noqa: BLE001
                    pass
                log_utility.print_run_info_f("SUCCESS, start gpfdist, at time [%d].\n", start_try)
                return proc, found_port
            except Exception:  # noqa: BLE001
                log_utility.print_run_info_f("FAIL, start gpfdist, at time [%d].\n", start_try)
        raise Exception("FAIL, start gpfdist after retries. pls check env if something wrong.")

    def start_gpf_dists(self, dir_name, port, log, gpfdist_extra_options):
        """Start a gpfdist process serving ``dir_name`` on ``port``; wait for it to listen."""
        has_extra = gpfdist_extra_options is not None and gpfdist_extra_options.strip() != ""
        if has_extra:
            log_utility.print_run_info_f("start gpfdist with command: [ gpfdist -d %s -p %d -l %s %s ] \n",
                                         dir_name, port, log, gpfdist_extra_options.strip())
            cmd = ["gpfdist", "-d " + dir_name, "-p " + str(port), "-l " + log, gpfdist_extra_options.strip()]
        else:
            log_utility.print_run_info_f("start gpfdist with command: [ gpfdist -d %s -p %d -l %s ] \n",
                                         dir_name, port, log)
            cmd = ["gpfdist", "-d " + dir_name, "-p " + str(port), "-l " + log]

        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, bufsize=1)

        started = False
        num_stdout_line = 0
        for line in proc.stdout:
            num_stdout_line += 1
            if "Serving HTTP on port" in line:
                started = True
                break

        if num_stdout_line == 0:
            for _line in proc.stderr:
                pass

        if not started:
            raise Exception("failed to start gpfdist")

        self._drain_pipe(proc.stdout)
        return proc

    @staticmethod
    def _drain_pipe(reader) -> None:
        def _run():
            try:
                for _ in reader:
                    pass
            except Exception:  # noqa: BLE001
                pass
        t = threading.Thread(target=_run, daemon=True)
        t.start()
