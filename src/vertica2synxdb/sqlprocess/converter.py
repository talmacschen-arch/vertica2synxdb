"""Config/regex-driven SQL statement rewriting.

Ported from the rule-engine parts of
com.hashdata.vt2hd.migrate.sqlprocess.SQLConverter.

Fidelity notes (behaviour is kept identical to the Java original, quirks and all):
  - Replacement group refs (``$1``) and whole-string ``matches`` semantics go
    through :mod:`..utility.java_regex`.
  - **Case sensitivity is preserved exactly per code path.** Most ``replaceAll``
    calls in the Java are case-sensitive (flags=0); patterns opt into
    case-insensitivity with an inline ``(?i)``. ``findAndProcess_way2`` is the
    one path that compiles with ``CASE_INSENSITIVE`` throughout.
  - ``doDatatypeConversion`` / ``...V2``: the ``matched`` flag uses Java
    ``String.matches`` (a *whole-string* fullmatch, rarely true on a full
    statement). It only gates logging and the V2 ``once`` break; the
    ``replaceAll`` runs regardless. Ported as-is.
  - ``doNullProcessing``: the Java finds the pattern case-insensitively but then
    calls ``String.replaceFirst`` (case-sensitive) to rewrite. That mismatch is
    reproduced faithfully (a ``NULL::`` in caps is detected but not rewritten).
"""

import re
from typing import List

from ..context import JobContext
from ..utility import java_regex, log_utility, string_utility


def _is_true(value) -> bool:
    """Java ``Boolean.valueOf(String)``: true only for the literal 'true'."""
    return value is not None and str(value).strip().lower() == "true"


def _dbg(ctx: JobContext, fmt: str, *args) -> None:
    if ctx.debug:
        log_utility.print_run_info_f(fmt, *args)


# --------------------------------------------------------------------------- #
# function conversion (sql-function rules)                                     #
# --------------------------------------------------------------------------- #
def do_function_conversion(input_file_name: str, stmts: List[str], ctx: JobContext) -> List[str]:
    converted: List[str] = []
    sql_functions = ctx.sql_functions or []

    for stmt in stmts:
        pre_stmt = stmt
        for one in sql_functions:
            scope_file_name = (one.get("scope-file-name") or "").strip()
            scope_fmt = one.get("scope-file-name-format") or ""
            scope_arr = scope_file_name.split(",")  # Java: scopeFileName.trim().split(",")

            if scope_fmt.lower() == "string":
                match_file_name = any(input_file_name.lower() == j.lower() for j in scope_arr)
            elif scope_fmt.lower() == "regex":
                match_file_name = any(java_regex.matches(input_file_name, j) for j in scope_arr)
            else:
                raise ValueError(
                    "Invalid scope-file-name-format, config [%s]" % one)

            if not match_file_name:
                continue

            from_ = one["from"]
            to = one["to"]
            match_type = one["match-type"]

            if match_type.lower() == "string":
                stmt_new = pre_stmt.replace(from_, to)
            elif match_type.lower() == "regex":
                stmt_new = pre_stmt
                # matchKeyContent: does the pattern occur anywhere?
                match_key_content = (
                    java_regex.replace_all(pre_stmt, from_, "...").lower() != pre_stmt.lower())
                if match_key_content:
                    if _is_true(one.get("check-column-datatype")):
                        stmt_new = _find_and_process_way2(
                            ctx, pre_stmt, from_, to,
                            one.get("check-column-group-number"),
                            one.get("check-column-datatype-trigger-condition"))
                    else:
                        stmt_new = java_regex.replace_all(pre_stmt, from_, to)
                        _dbg(ctx, "replaceAll(), before [%s], after [%s]\n", pre_stmt, stmt_new)
            else:
                raise ValueError("Invalid match-type, config [%s]" % one)

            pre_stmt = stmt_new  # chain to next rule

        converted.append(pre_stmt)

    return converted


def _find_and_process_way2(ctx: JobContext, pre_stmt: str, from_: str, to: str,
                           check_col_group_number, trigger_cond) -> str:
    """Datatype-aware function rewrite (CASE_INSENSITIVE throughout).

    Splits ``pre_stmt`` into alternating non-match / match parts; for each matched
    part, extracts the column name (group ``check_col_group_number``), looks up its
    declared type in the script's create-table statements, and only rewrites the
    part when that type contains ``trigger_cond``.
    """
    pattern = re.compile(from_, re.IGNORECASE)
    group_num = int(check_col_group_number)

    # 1) split: keep matched spans and the gaps between them as separate parts
    sep_parts: List[str] = []
    pre_index = 0
    for m in pattern.finditer(pre_stmt):
        sep_parts.append(pre_stmt[pre_index:m.start()])
        sep_parts.append(pre_stmt[m.start():m.end()])
        pre_index = m.end()
    sep_parts.append(pre_stmt[pre_index:])

    # 2) process each part
    converted_parts: List[str] = []
    for one_part in sep_parts:
        m = pattern.search(one_part)
        if not m:
            converted_parts.append(one_part)
            continue

        str_with_col = m.group(group_num)
        col_name = string_utility.remove_schema_name(str_with_col)
        # Java builds this pattern by raw String.format (no escaping) -> faithful.
        col_name_type_pattern = re.compile("%s\\s+(\\S+)\\s+" % col_name, re.IGNORECASE)

        one_part_added = False
        for one_create in ctx.get_all_create_table_stmts():
            if col_name not in one_create:
                continue
            m_type = col_name_type_pattern.search(one_create)
            if m_type:
                extracted_datatype = m_type.group(1)
                if trigger_cond in extracted_datatype:
                    one_part_new = java_regex.replace_first(one_part, from_, to, flags=re.IGNORECASE)
                    converted_parts.append(one_part_new)
                    one_part_added = True
                break  # found the column's type def; stop scanning create tables
            # has the column substring but no type def -> keep scanning
        if not one_part_added:
            converted_parts.append(one_part)

    return "".join(converted_parts)


# --------------------------------------------------------------------------- #
# datatype conversion (datatype-map)                                           #
# --------------------------------------------------------------------------- #
def do_datatype_conversion(stmts: List[str], ctx: JobContext) -> List[str]:
    converted: List[str] = []
    datatype = ctx.datatype or []

    for stmt in stmts:
        pre_stmt = stmt
        for one in datatype:
            from_ = one["from"]
            to = one["to"]
            match_type = one["match-type"]

            if match_type.lower() == "string":
                stmt_new = pre_stmt.replace(from_, to)
                matched = from_ in pre_stmt
            elif match_type.lower() == "regex":
                stmt_new = java_regex.replace_all(pre_stmt, from_, to)
                matched = java_regex.matches(pre_stmt, from_)
            else:
                raise ValueError("Invalid match-type, config [%s]" % one)
            _dbg(ctx, "datatype rule [%s]->[%s] matched [%s]\n", from_, to, matched)
            pre_stmt = stmt_new
        converted.append(pre_stmt)

    return converted


def do_datatype_conversion_v2(stmts: List[str], ctx: JobContext) -> List[str]:
    datatype_map_groups = ctx.datatype_v2
    if not datatype_map_groups:
        return stmts  # faithful: no mapping -> return input unchanged

    converted: List[str] = []
    for stmt in stmts:
        pre_stmt = stmt
        for one_group in datatype_map_groups:
            description = one_group.get("description") or ""
            mapping_rule_logic = one_group["mapping-rule-logic"]
            rules = one_group.get("mapping-rule-list") or []

            if ("collate C" in description or "collateC" in description) and not ctx.do_add_collate_c:
                continue

            for one in rules:
                from_ = one["from"]
                to = one["to"]
                match_type = one["match-type"]

                if match_type.lower() == "string":
                    stmt_new = pre_stmt.replace(from_, to)
                    matched = from_ in pre_stmt
                elif match_type.lower() == "regex":
                    stmt_new = java_regex.replace_all(pre_stmt, from_, to)
                    matched = java_regex.matches(pre_stmt, from_)
                else:
                    raise ValueError("Invalid match-type, config [%s]" % one)
                pre_stmt = stmt_new

                if matched:
                    if mapping_rule_logic.lower() == "once":
                        break
                    elif mapping_rule_logic.lower() == "all":
                        continue
                    else:
                        raise ValueError("invalid mapping-rule-logic value: " + mapping_rule_logic)
        converted.append(pre_stmt)

    return converted


# --------------------------------------------------------------------------- #
# schema-name mapping (schema-map / schema-map-to-account)                     #
# --------------------------------------------------------------------------- #
def do_schema_map_conversion(stmts: List[str], ctx: JobContext) -> List[str]:
    return [do_schema_map_conversion_one_stmt(s, ctx) for s in stmts]


def do_schema_map_conversion_one_stmt(stmt: str, ctx: JobContext) -> str:
    pre_stmt = stmt
    schema_map_to_account = ctx.schema_map_to_account

    if schema_map_to_account:
        # collapse any schema prefix to a single target account
        from_, to = "", ""
        if java_regex.matches(stmt, r"[\s\S]*\w+\.\w+\.\w+[\s\S]*"):
            from_ = r"(\w+)\.(\w+)\.(\w+)"
            to = "%s.$2.$3" % schema_map_to_account
        elif java_regex.matches(stmt, r"[\s\S]*\w+\.\w+[\s\S]*"):
            from_ = r"(\w+)\.(\w+)"
            to = "%s.$2" % schema_map_to_account
        elif java_regex.matches(stmt, r"[\s\S]*\w+\.[\s\S]*"):
            from_ = r"(\w+)\."
            to = "%s." % schema_map_to_account
        pre_stmt = java_regex.replace_all(stmt, from_, to)
    else:
        schema_map = ctx.schema_map or []
        for one in schema_map:
            from_ = one["from"]
            to = one["to"]
            match_type = one["match-type"]
            if match_type.lower() == "string":
                stmt_new = pre_stmt.replace(from_, to)
            elif match_type.lower() == "regex":
                stmt_new = java_regex.replace_all(pre_stmt, from_, to)
            else:
                raise ValueError("Invalid match-type, config [%s]" % one)
            pre_stmt = stmt_new

    return pre_stmt


# --------------------------------------------------------------------------- #
# include-table -> target-table name mapping                                  #
# --------------------------------------------------------------------------- #
def do_table_map_conversion(stmts: List[str], ctx: JobContext) -> List[str]:
    return [do_table_map_conversion_one_stmt(s, ctx) for s in stmts]


def do_table_map_conversion_one_stmt(stmt: str, ctx: JobContext) -> str:
    include_table = ctx.include_table
    target_table = ctx.target_table

    if (string_utility.is_empty_string(stmt)
            or string_utility.is_empty_string(include_table)
            or string_utility.is_empty_string(target_table)):
        return stmt

    to = target_table
    schema_name = string_utility.get_schema_name(include_table)
    if string_utility.is_not_empty_string(schema_name):
        to = "%s.%s" % (schema_name, target_table)

    # four position variants, applied in sequence (exact-match intent)
    pairs = [
        (r"(?i)([\s]+)%s([\s]+|\.)" % include_table, "$1%s$2" % to),
        (r"(?i)^%s([\s]+|\.)" % include_table, "%s$1" % to),
        (r"(?i)([\s]+)%s([\.]?)$" % include_table, "$1%s$2" % to),
        (r"(?i)^%s([\.]?)$" % include_table, "%s$1" % to),
    ]
    pre_stmt = stmt
    for from_, to_repl in pairs:
        pre_stmt = java_regex.replace_all(pre_stmt, from_, to_repl)
    return pre_stmt


# --------------------------------------------------------------------------- #
# null::<type> as <col>  ->  null::<col-declared-type> as <col>                #
# --------------------------------------------------------------------------- #
_NULL_PATTERN = r"null::(\w+)(\s+)as(\s+)(\w+)"


def do_null_processing(stmts: List[str], ctx: JobContext) -> List[str]:
    column_datatype_map = ctx.column_datatype_map
    if not column_datatype_map:
        return stmts

    converted: List[str] = []
    for stmt in stmts:
        new_lines: List[str] = []
        for one_line in stmt.split("\n"):
            one_line_new = one_line
            if "null::" in one_line:
                m = re.search(_NULL_PATTERN, one_line, re.IGNORECASE)
                if m:
                    col_name = m.group(4)
                    col_type = column_datatype_map.get(col_name)
                    if string_utility.is_not_empty_string(col_type):
                        null_new = "null::%s%sas%s%s" % (col_type, m.group(2), m.group(3), m.group(4))
                        # Java rewrites with String.replaceFirst -> CASE SENSITIVE (flags=0)
                        one_line_new = java_regex.replace_first(one_line, _NULL_PATTERN, null_new)
                        new_lines.append(one_line_new)
                        continue
            new_lines.append(one_line_new)

        stmt_new = "\n".join(new_lines)
        if stmt.endswith("\n"):
            stmt_new += "\n"
        converted.append(stmt_new)

    return converted
