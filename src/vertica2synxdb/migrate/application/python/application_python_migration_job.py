"""ApplicationPythonMigrationJob — convert customer Python scripts that embed
Vertica SQL into SynxDB-compatible scripts.

Ported from
``migrate.application.python.ApplicationPythonMigrationJob``.
This job does **no database access** — it is a pure text transformation over a
tree of ``*.py`` scripts:

  1. For each ``*.py`` under ``--input-folder-python`` (recursively; an optional
     ``--include-python <name>`` restricts it to one script):
       - extract every embedded SQL block (``verticasql[.append](''' … ''')`` and
         the ``verticasql_check`` variant), rewrite the SQL with the M6/M9a
         converters (native DDL → function → null), then rewrite the surrounding
         Python (element renames + connection normalisation, MySql alert conn,
         and optionally drop→add/truncate partition);
       - OR, if a same-named file exists under ``--manual-python-dir``, use that
         hand-edited file verbatim (only schema-map applied);
       - write the result under ``--output-folder-python`` mirroring the input's
         relative sub-path, and (optionally) symlink the common python lib next to
         it.
  2. With ``--job-subtype tablename`` it instead writes, per script, the sorted
     list of *source* tables the script reads that it does not itself create
     (``<name>.py.tablename.list``) — the input to a later data migration.

The SQL/Python rewrite rules live in :mod:`sqlprocess.converter` (M9a); this
module is the driver (block scanner + file I/O + per-file orchestration) ported
from the Java ``doIt`` / ``extractSQLThenConvert_generalWay``.
"""

import os
import re
from typing import Dict, List, Optional, Tuple

from ....common.job import Job
from ....context import JobContext
from ....sqlprocess import converter
from ....utility import (
    file_utility,
    file_writer_util,
    java_regex,
    log_utility,
    message_utility,
    string_utility,
)
from . import conversion_check

SEP = os.sep
CHECK_REPORT_NAME = "conversion_check.txt"


class ApplicationPythonMigrationJob(Job):
    def do_it(self, ctx: JobContext) -> bool:
        log_utility.print_run_info_f("[ApplicationMigration]\n")

        final_result = True

        if not ctx.get_input_folder_python():
            log_utility.print_run_info_f("Input folder (python) is null or empty.")
            return False

        input_dir = ctx.get_input_folder_python()
        script_files = file_utility.list_files(input_dir)

        manual_python_files: List[str] = []
        if string_utility.is_not_empty_string(ctx.get_manual_python_dir()):
            manual_python_files = file_utility.list_files(ctx.get_manual_python_dir())

        if len(script_files) == 0:
            log_utility.print_run_info_f(
                "Input folder (python) [%s] has no file.", ctx.get_input_folder_python())
            return False

        candidate_python_script_file_list: List[str]
        input_python = ctx.get_include_python()
        if input_python:
            found_script_file = None
            for path in script_files:
                match_str = r"[\s\S]*/+%s.py" % input_python
                if ctx.is_debug():
                    log_utility.print_run_info_f(
                        "python [%s], matchStr [%s] \n", path, match_str)
                if java_regex.matches(path, match_str):
                    if ctx.is_debug():
                        log_utility.print_run_info_f("found matched python [%s] \n", path)
                    found_script_file = path
                    break
                elif ctx.is_debug():
                    log_utility.print_run_info_f("not match.  \n")
            candidate_python_script_file_list = [found_script_file] if found_script_file else []
        else:
            candidate_python_script_file_list = script_files

        if len(candidate_python_script_file_list) == 0:
            log_utility.print_run_info_f(
                "Input folder (python) [%s] finally has no file.", ctx.get_input_folder_python())
            return False

        is_tablename = (ctx.get_job_sub_type() is not None
                        and ctx.get_job_sub_type().lower() == "tablename")
        if is_tablename:
            log_utility.print_run_info_f("[subTask: get table names.]\n")

        common_python_lib_file_path = ctx.get_python_lib_file_path()
        create_link = ctx.get_create_link_to_python_lib_file_path()
        python_lib_link_created_dir = set()
        check_report: List[str] = []

        for file_path in candidate_python_script_file_list:
            result = False
            try:
                input_folder_python = ctx.get_input_folder_python() + "/"

                regex_path_string = (
                    java_regex.replace_all(input_folder_python, r"/+", "/")
                    .replace("/", "/+").replace(".", r"\.") + "/*")

                parent_path_name = java_regex.replace_all(
                    (os.path.dirname(file_path) + "/"), r"/+", "/")
                relative_path = java_regex.replace_all(parent_path_name, regex_path_string, "")

                file_name = os.path.basename(file_path)
                log_utility.print_run_info_f(
                    "Processing file: name [%s], absolution path [%s] \n",
                    file_name, os.path.abspath(file_path))

                if ctx.is_debug():
                    log_utility.print_run_info_f(
                        "debug, parentPathName [%s], regexPathString [%s], relativePath [%s]. \n",
                        parent_path_name, regex_path_string, relative_path)

                ctx.reset_all_create_table_stmts()
                ctx.reset_all_create_table_data_table_names()

                if not file_name.endswith(".py"):
                    log_utility.print_run_info_f(
                        "Not python script file, ignore, file: %s \n", os.path.abspath(file_path))
                    result = True
                    continue

                file_utility.create_dir(ctx.get_output_folder_python() + SEP + relative_path)
                output_file_path = (
                    ctx.get_output_folder_python() + SEP + relative_path + SEP + file_name)

                found_manual_python_file = None
                for manual_python_file in manual_python_files:
                    if os.path.basename(manual_python_file) == file_name:
                        found_manual_python_file = manual_python_file
                        log_utility.print_run_info_f(
                            "Found a matched manual work python file: %s \n", manual_python_file)
                        break

                if found_manual_python_file is not None:
                    manual_script_content = _read_all_lines(found_manual_python_file)

                    if (ctx.get_do_schema_map_of_script() or "").lower() == "true":
                        log_utility.print_run_info_f(
                            "Do schema map (content from file: %s) \n", found_manual_python_file)
                        schema_in_script_conversion_result = (
                            converter.do_schema_map_conversion_on_python_stmt(
                                manual_script_content, ctx))
                    else:
                        schema_in_script_conversion_result = manual_script_content

                    file_writer_util.write_to_file(
                        output_file_path, schema_in_script_conversion_result, True)
                    log_utility.print_run_info_f(
                        "Write result file: %s (from file: %s after schema map conversion) \n",
                        output_file_path, found_manual_python_file)
                    log_utility.print_run_info_f(
                        "To see diff \n\tdiff -b %s %s \n",
                        os.path.abspath(file_path), output_file_path)
                else:
                    script_content = _read_all_lines(file_path)

                    if is_tablename:
                        output_file_path += ".tablename.list"

                    converted_script = self.extract_sql_then_convert_general_way(
                        file_name, script_content, ctx)

                    if (ctx.get_do_schema_map_of_script() or "").lower() == "true":
                        log_utility.print_run_info_f("Do schema map \n")
                        schema_in_script_conversion_result = (
                            converter.do_schema_map_conversion_on_python_stmt(
                                converted_script, ctx))
                    else:
                        schema_in_script_conversion_result = converted_script

                    file_writer_util.write_to_file(
                        output_file_path, schema_in_script_conversion_result, True)

                    if not is_tablename:
                        check_report.extend(self._check_converted(
                            file_path, script_content,
                            output_file_path, schema_in_script_conversion_result,
                            ctx.column_datatype_map))

                    if is_tablename:
                        log_utility.print_run_info_f(
                            "Write table name list to: %s \n", output_file_path)
                        log_utility.print_run_info_f(
                            "To see table name list \n\tcat %s \n", output_file_path)
                    else:
                        log_utility.print_run_info_f(
                            "Write convert result file: %s \n", output_file_path)
                        log_utility.print_run_info_f(
                            "To see diff \n\tdiff -b %s %s \n",
                            os.path.abspath(file_path), output_file_path)

                if (string_utility.is_not_empty_string(create_link)
                        and create_link.lower() == "true"):
                    if string_utility.is_not_empty_string(common_python_lib_file_path):
                        common_lib_name = os.path.basename(common_python_lib_file_path)
                        target_python_lib_file_path = (
                            ctx.get_output_folder_python() + SEP + relative_path
                            + SEP + common_lib_name)

                        if target_python_lib_file_path not in python_lib_link_created_dir:
                            log_utility.print_run_info_f(
                                "Create symbol link: [%s] --> [%s] \n",
                                target_python_lib_file_path, common_python_lib_file_path)

                            if os.path.lexists(target_python_lib_file_path):
                                os.remove(target_python_lib_file_path)
                            os.symlink(common_python_lib_file_path, target_python_lib_file_path)

                            python_lib_link_created_dir.add(target_python_lib_file_path)

                result = True
            except Exception as e:  # noqa: BLE001 — faithful to Java per-file catch
                log_utility.print_run_info_f("%s", str(e))
                import traceback
                traceback.print_exc()
                result = False
                final_result = False
                check_report.append(
                    "%s: conversion failed: %s" % (os.path.normpath(file_path), e))
                # loop to next python script
            finally:
                if is_tablename:
                    summary_info = (
                        "job [python], job subtype [tablename], result [%s], python script [%s]\n"
                        % (message_utility.get_run_result_str_code(result),
                           file_utility.get_file_name(os.path.abspath(file_path))))
                else:
                    summary_info = (
                        "job [python], result [%s], python script [%s]\n"
                        % (message_utility.get_run_result_str_code(result),
                           file_utility.get_file_name(os.path.abspath(file_path))))
                log_utility.print_run_info_f("%s", summary_info)
                log_utility.print_summary_info_f("%s", summary_info)

        if not is_tablename:
            report_path = ctx.get_output_folder_python() + SEP + CHECK_REPORT_NAME
            file_writer_util.write_to_file(
                report_path, check_report or ["nothing to review"], True)
            log_utility.print_run_info_f("Write conversion check report: %s \n", report_path)

        return final_result

    def _check_converted(self, source_path: str, source_lines: List[str],
                         output_path: str, output_lines: List[str],
                         datatypes: Optional[Dict[str, str]]) -> List[str]:
        """Report what the conversion did not cover (see conversion_check). Does not
        affect the job result."""
        report = [
            "%s:%d: %s: %s" % (os.path.normpath(path), f.line, f.kind, f.text)
            for path, findings in (
                (source_path, conversion_check.find_unconverted_sql(
                    source_lines, self._converted_ranges)),
                (output_path, conversion_check.find_vertica_leftovers(output_lines)),
                (output_path, conversion_check.find_numeric_text_order(output_lines)),
                (output_path, conversion_check.find_mixed_types(
                    output_lines, datatypes)),
                (output_path, conversion_check.find_undistributed_temp_tables(output_lines)))
            for f in findings]
        for line in report:
            log_utility.print_run_info_f("[WARN] %s\n", line)
        if report:
            log_utility.print_summary_info_f(
                "%s", "job [python], check [WARN], python script [%s], items to review [%d]\n"
                % (os.path.basename(source_path), len(report)))
        return report

    def extract_sql_then_convert_general_way(
            self, file_name: str, input_code_lines: List[str], ctx: JobContext) -> List[str]:
        log_utility.print_run_info_f("Extract SQL from Python script file then convert\n")

        debug = ctx.is_debug()
        total = len(input_code_lines)
        sql_element_conversion_result: List[str] = []
        self._converted_ranges: List[Tuple[int, int]] = []  # 1-based, for the check

        if debug:
            log_utility.print_run_info_f("inputCodeLines: " + "\n".join(input_code_lines))

        cur = 0
        while cur < total:
            current_line = input_code_lines[cur]

            no_space_line = current_line.strip().replace(" ", "")
            no_space_next_line = ""
            if (cur + 1) < total:
                no_space_next_line = input_code_lines[cur + 1].strip().replace(" ", "")

            starts_block = (
                (no_space_line.startswith("verticasql.append('''")
                 or no_space_line.startswith("verticasql='''"))
                or (no_space_line.startswith("verticasql.append(")
                    and no_space_next_line.startswith("'''"))
                or (no_space_line.startswith("verticasql_check.append('''")
                    or no_space_line.startswith("verticasql_check='''"))
                or (no_space_line.startswith("verticasql_check.append(")
                    and no_space_next_line.startswith("'''"))
            )

            if starts_block:
                block_start = cur + 1
                extracted_sqls: List[str] = []
                after_last_3_quote = ""
                potential_first_line = ""
                potential_last_line = ""

                # verticasql.append( \n ''' ...  — advance onto the ''' line
                if (no_space_line.startswith("verticasql.append(")
                        and "'''" not in no_space_line
                        and no_space_next_line.startswith("'''")):
                    cur += 1
                    current_line = input_code_lines[cur]

                before_first_3_quote = re.sub(r"'''.*", "'''", current_line)

                if (no_space_line.startswith("verticasql.append(")
                        and no_space_next_line.startswith("'''")):
                    before_first_3_quote = input_code_lines[cur - 1] + "\n" + before_first_3_quote

                if current_line.find("'''") != current_line.rfind("'''"):
                    # SQL in one line
                    after_last_3_quote = re.sub(r".*'''", "'''", current_line)

                    m = re.search(r"'''(.+?)'''", current_line, re.IGNORECASE)
                    if m:
                        extracted_sqls.append(m.group(1))
                        potential_last_line = potential_first_line = m.group(1)
                    else:
                        raise ValueError(
                            "Should not happen, unexpected line [%s]" % current_line)

                    cur += 1
                else:
                    # multi-line
                    potential_first_line = re.sub(r".*'''", "", current_line)
                    if potential_first_line != "":
                        extracted_sqls.append(potential_first_line)

                    nxt = cur + 1
                    next_line = ""
                    while nxt < total:
                        next_line = input_code_lines[nxt]
                        if "'''" in next_line.strip():
                            after_last_3_quote = re.sub(r".*'''", "'''", next_line)
                            break
                        nxt += 1

                    extracted_sqls.extend(input_code_lines[cur + 1:nxt])

                    potential_last_line = re.sub(r"'''.*", "", next_line)
                    if potential_last_line != "":
                        extracted_sqls.append(potential_last_line)

                    cur = nxt + 1

                # one SQL block extracted -> run it through the converters
                joined = "\n".join(extracted_sqls)

                if (ctx.get_job_sub_type() is not None
                        and ctx.get_job_sub_type().lower() == "tablename"):
                    converter.get_table_names([joined], ctx)

                native_conversion_result = converter.do_native_conversion([joined], ctx)
                # schema-map on python stmt is intentionally NOT applied here (Java
                # keeps it commented out in this path); it runs once per file later.
                schema_map_conversion_result = native_conversion_result
                function_conversion_result = converter.do_function_conversion(
                    file_name, schema_map_conversion_result, ctx)
                null_extra_conversion_result = converter.do_null_processing(
                    function_conversion_result, ctx)
                final_sql_conversion_result = null_extra_conversion_result

                if potential_first_line == "":
                    convert_result_sql = (
                        before_first_3_quote + "\n" + "\n".join(final_sql_conversion_result))
                else:
                    convert_result_sql = (
                        before_first_3_quote + "\n".join(final_sql_conversion_result))

                if potential_last_line == "":
                    convert_result_sql += "\n" + after_last_3_quote
                else:
                    convert_result_sql += after_last_3_quote

                sql_element_conversion_result.append(convert_result_sql)
                self._converted_ranges.append((block_start, cur))
                # cur already advanced above
            else:
                sql_element_conversion_result.append(current_line)
                cur += 1

        if (ctx.get_job_sub_type() is not None
                and ctx.get_job_sub_type().lower() == "tablename"):
            existing_table_names_set = set()
            for table_name in ctx.get_all_data_table_names():
                if table_name not in ctx.get_all_create_table_names():
                    if "%" in table_name:
                        var_def = converter.get_var_def(table_name, input_code_lines, ctx)
                        if string_utility.is_not_empty_string(var_def):
                            existing_table_names_set.add(var_def)
                    else:
                        existing_table_names_set.add(table_name)
            return sorted(existing_table_names_set)

        python_element_conversion_result = converter.do_python_element_conversion(
            file_name, sql_element_conversion_result, ctx)
        python_extra_conversion_result = converter.do_python_extra_conversion(
            file_name, python_element_conversion_result, ctx)

        if ctx.is_behavior_option_python_conversion_change_drop_partition():
            final_conversion_result = converter.do_extra_drop_partition_change_conversion(
                file_name, python_extra_conversion_result, ctx)
        else:
            final_conversion_result = python_extra_conversion_result

        return final_conversion_result


def _read_all_lines(path: str) -> List[str]:
    """Java ``Files.readAllLines`` (UTF-8): lines without their terminators, and no
    trailing empty element when the file ends with a newline."""
    with open(path, "r", encoding="utf-8") as f:
        return f.read().splitlines()
