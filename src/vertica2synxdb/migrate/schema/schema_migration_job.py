"""Schema migration job, ported from migrate/schema/SchemaMigrationJob.java.

Three phases (per input table / file):
  1. extract  — ONLINE only: for each ``--include-table`` run
     ``SELECT EXPORT_OBJECTS('', '<table>')`` on the source Vertica and write the
     result to ``<input-folder-model>/<table>.sql``. OFFLINE: the ``.sql`` files
     already exist in the input folder.
  2. convert  — for every ``.sql`` file: read → ``do_native_conversion`` →
     ``do_table_map_conversion`` → ``do_schema_map_conversion`` →
     ``do_function_conversion``; write to ``<output-folder-model>/<file>``.
     (table-map before schema-map, as the Java notes: doing schema-map first makes
     the later table-map harder.)
  3. execute  — ONLINE only, when a dest host is configured: read each converted
     file and run its statements on the target via ``executor.execute_sqls``.

Faithful to the Java: one table/file failing does not abort the run (it is logged,
``final_result`` becomes False, and the loop continues); offline mode stops after
the convert phase and leaves the artifacts for inspection/diff.
"""

import os
from typing import List

from ...common.job import Job
from ...context import JobContext
from ...utility import (
    log_utility,
    message_utility,
    string_utility,
    file_utility,
    file_writer_util,
)
from ...sqlprocess import script_reader, converter, executor
from ... import connection


class SchemaMigrationJob(Job):
    def do_it(self, ctx: JobContext) -> bool:
        log_utility.print_run_info_f("[SchemaMigration]\n")

        # Guard on the configured leaf (the Java checks the composed path, but with
        # unset parts that path would be a non-empty "null/..." string; checking the
        # leaf is the same intent — "was the model folder configured?").
        if string_utility.is_empty_string(ctx.input_folder_model):
            log_utility.print_run_info_f(
                "input folder model is null or empty [%s], just return\n", ctx.input_folder_model)
            return False
        if string_utility.is_empty_string(ctx.output_folder_model):
            log_utility.print_run_info_f(
                "output folder model is null or empty [%s], just return\n", ctx.output_folder_model)
            return False

        input_folder = ctx.get_input_folder_model()
        output_folder = ctx.get_output_folder_model()

        final_result = True
        online = (ctx.mode or "").lower() == "online"

        # ---- phase 1: gather the list of .sql files to convert ---------------
        if online:
            convert_candidates, final_result = self._extract_online(ctx, input_folder, final_result)
        else:
            # offline: bare file names in the input folder (Java File.list(), not
            # recursive; file_utility.list_files would return full recursive paths).
            try:
                convert_candidates = sorted(os.listdir(input_folder))
            except OSError:
                convert_candidates = []

        log_utility.print_run_info_f(
            "== start convert input table structure sql files: %s == \n", convert_candidates)

        # ---- phase 2: convert each file --------------------------------------
        execute_candidates: List[str] = []
        for candidate in convert_candidates:
            ok = False
            candidate_path = os.path.join(input_folder, candidate)
            try:
                log_utility.print_run_info_f("Convert file [%s] \n", candidate_path)
                if not candidate_path.endswith(".sql"):
                    log_utility.print_run_info_f(
                        "Not SQL script file, ignore, file: %s \n", candidate_path)
                    ok = True
                    continue

                result_path = os.path.join(output_folder, candidate)
                file_utility.remove_file(result_path)

                script_content = script_reader.read(candidate_path, ctx)
                native = converter.do_native_conversion(script_content, ctx)
                # table-map first, then schema-map (Java note: reverse order is harder)
                table_mapped = converter.do_table_map_conversion(native, ctx)
                schema_mapped = converter.do_schema_map_conversion(table_mapped, ctx)
                function_converted = converter.do_function_conversion(candidate, schema_mapped, ctx)

                file_writer_util.write_to_file(result_path, function_converted, False)
                log_utility.print_run_info_f("Write convert result file: %s \n", result_path)
                log_utility.print_run_info_f(
                    "To see diff \n\tdiff -b %s %s \n", candidate_path, result_path)

                execute_candidates.append(result_path)
                ok = True
            except Exception as e:  # one file failing must not abort the run
                log_utility.print_run_info_f("%s\n", e)
                final_result = False
            finally:
                log_utility.print_run_info_f(
                    "Convert file [%s],  result [%s] \n ",
                    candidate_path, message_utility.get_run_result_str_code(ok))

        log_utility.print_run_info_f(
            "== finish convert input table structure sql files: %s == \n", convert_candidates)

        # ---- phase 3: execute on the target (online + dest configured) -------
        if online and string_utility.is_not_empty_string(ctx.dest_host):
            final_result = self._execute_target(ctx, execute_candidates, final_result)
        elif not online:
            log_utility.print_run_info_f(
                "job [model], mode [offline], done, input folder [%s], output folder [%s]\n",
                input_folder, output_folder)

        return final_result

    # ------------------------------------------------------------------ #
    def _extract_online(self, ctx: JobContext, input_folder: str, final_result: bool):
        """ONLINE phase 1: pull each include-table's DDL via EXPORT_OBJECTS."""
        log_utility.print_run_info_f(
            "== start table model from Vertica [%s] == \n", ctx.include_table)

        candidates: List[str] = []
        conn = connection.get_connection(ctx, "src")
        include_tables = (ctx.include_table or "").split(",")

        for one_table in include_tables:
            one_table = one_table.strip()
            if string_utility.is_empty_string(one_table):
                continue
            ok = False
            try:
                output_path = os.path.join(input_folder, one_table + ".sql")
                file_utility.remove_file(output_path)

                get_schema_sql = "SELECT EXPORT_OBJECTS('', '%s' );" % one_table
                log_utility.print_run_info_f(
                    "execute sql [%s] at [%s] \n", get_schema_sql,
                    "%s:%s/%s" % (ctx.source_host, ctx.source_port, ctx.source_db_name))

                cur = conn.cursor()
                try:
                    cur.execute(get_schema_sql)
                    row = cur.fetchone()
                    src_metadata = row[0] if row is not None else None
                finally:
                    cur.close()

                if string_utility.is_not_empty_string(src_metadata):
                    file_writer_util.write_to_file(output_path, [src_metadata], False)
                    log_utility.print_run_info_f(
                        "Write table [%s] metadata to file [%s] \n", one_table, output_path)
                ok = True
                # add only after a successful pull, so a failed table skips convert
                candidates.append(one_table + ".sql")
            except Exception as e:
                log_utility.print_run_info_f("%s\n", e)
                final_result = False
            finally:
                log_utility.print_run_info_f(
                    "get schema from Vertica, result [%s], table [%s] \n",
                    message_utility.get_run_result_str_code(ok), one_table)

        log_utility.print_run_info_f(
            "== finish table model from Vertica [%s] == \n", ctx.include_table)
        return candidates, final_result

    def _execute_target(self, ctx: JobContext, execute_candidates: List[str], final_result: bool):
        """ONLINE phase 3: run each converted file's statements on the target."""
        log_utility.print_run_info_f(
            "== start create model in target [%s] == \n", ctx.include_table)
        for execute_path in execute_candidates:
            ok = False
            try:
                log_utility.print_run_info_f("Execute file [%s] \n", execute_path)
                script_content = script_reader.read(execute_path, ctx)
                executor.execute_sqls(ctx, "dst", script_content)
                ok = True
            except Exception as e:
                log_utility.print_run_info_f("%s\n", e)
                final_result = False
            finally:
                log_utility.print_run_info_f(
                    "job [model], mode [online], result [%s], table script [%s], "
                    "create table in target \n",
                    message_utility.get_run_result_str_code(ok),
                    file_utility.get_file_name(execute_path))
        log_utility.print_run_info_f(
            "== finish create model in target [%s] == \n", ctx.include_table)
        return final_result
