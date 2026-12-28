"""Config/regex-driven SQL statement rewriting.

Ported from the rule-engine parts of
migrate.sqlprocess.SQLConverter.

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
from functools import lru_cache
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
    from . import structural  # it uses this module

    converted: List[str] = []
    sql_functions = ctx.sql_functions or []

    for stmt in stmts:
        pre_stmt = structural.rewrite_strcat(stmt)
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

        converted.append(_widen_casts(structural.rewrite(_native_regexp_replace(pre_stmt))))

    return converted


# Not in the Java tool. The rules for regexp_replace need a plain column as first argument and
# leave every other call to orafce, which the target may not have.
_REGEXP_REPLACE = re.compile(r"oracle\.regexp_replace\s*\(", re.IGNORECASE)
_PLAIN_CHARACTER = re.compile(r"'[^'\\.^$|?*+()\[\]{}]'\Z")
_POSSESSIVE = re.compile(r"(\\.|\[\^?\]?[^\]]*\])|([*+?}])\+")


def _call_arguments(sql: str, start: int):
    """Arguments of the call whose "(" is before ``start``, and the offset after its ")".

    None if the parentheses do not match or there is a comment.
    """
    args, depth, begin, i = [], 0, start, start
    while i < len(sql):
        ch = sql[i]
        if ch == "'":
            i = sql.find("'", i + 1)    # '' inside a string: the next string starts at once
            if i < 0:
                return None
        elif sql.startswith(("--", "/*"), i):
            return None
        elif ch == "(":
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
        elif ch in ",)" and not depth:
            args.append(sql[begin:i].strip())
            begin = i + 1
            if ch == ")":
                return args, begin
        i += 1
    return None


def _without_possessive(pattern: str):
    """The target has no possessive quantifiers (``a*+``). At the end of a pattern a plain one
    matches the same. None if there is one elsewhere."""
    def plain(m):
        if m.group(1):
            return m.group()
        return m.group(2) if re.match(r"\)*\$?'\Z", pattern[m.end():]) else "\0"
    result = _POSSESSIVE.sub(plain, pattern)
    return None if "\0" in result else result


def _native_regexp_replace(sql: str) -> str:
    # From right to left, so that the arguments of a call are done before the call.
    for m in reversed(list(_REGEXP_REPLACE.finditer(sql))):
        call = _call_arguments(sql, m.end())
        if call is None:
            continue
        args, end = call
        if args[3:] not in ([], ["1"], ["1", "0"]) or len(args) < 2:
            continue    # a start position, one occurrence, or modifiers
        text, pattern, new = (args + ["''"])[:3]
        if pattern.startswith("'"):
            pattern = _without_possessive(pattern)
            if pattern is None:
                continue
        if _PLAIN_CHARACTER.match(pattern) and re.match(r"'[^'\\]*'\Z", new):
            native = "pg_catalog.replace(%s, %s, %s)" % (text, pattern, new)
        else:
            native = "pg_catalog.regexp_replace(%s, %s, %s, 'g')" % (text, pattern, new)
        sql = sql[:m.start()] + native + sql[end:]
    return sql


# Not in the Java tool. On Vertica every integer type has 64 bits, and NUMBER without a precision
# is NUMERIC(38,0). In code, as the target cannot cast a boolean to bigint: that needs a look at
# the whole expression.
_CAST_OPERATOR = re.compile(r"::\s*(?:(int|integer|smallint|tinyint)|(number)\b(?!\s*\())\b(?!\s*\[)",
                            re.IGNORECASE)
_CAST_CALL = re.compile(r"\bcast\s*\(", re.IGNORECASE)
_CAST_TYPE = re.compile(r"\bas\s+(?:(int|integer|smallint|tinyint)|(number))\s*\Z", re.IGNORECASE)
_QUOTED = re.compile(r"'[^']*'|--[^\n]*|/\*.*?\*/", re.DOTALL)
_COMPARISON = re.compile(r"[<>=]|\b(?:is|like|ilike|in|between|and|or|not)\b", re.IGNORECASE)
_BOOLEAN_CALL = re.compile(r"(?:\w+\.)?(?:\w*like|isutf8|bool_and|bool_or|every)\s*\Z", re.IGNORECASE)
_NOT_A_CALL = {"and", "or", "not", "in", "when", "then", "else", "where", "on", "having", "select",
               "by", "as", "like", "between", "case"}


def _is_boolean(expression: str) -> bool:
    """``expression`` without strings and comments. True if in doubt."""
    expression = expression.strip()
    if expression.lower() in ("true", "false"):
        return True
    if re.match(r"case\b", expression, re.IGNORECASE):
        return False
    flat, depth, last_open, groups = [], 0, 0, 0
    for i, ch in enumerate(expression):
        if ch == "(":
            if depth == 0:
                last_open, groups = i, groups + 1
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0:
            flat.append(ch)
    if _COMPARISON.search("".join(flat)):
        return True
    if groups == 1 and expression.endswith(")"):
        name = expression[:last_open]
        return _is_boolean(expression[1:-1]) if not name else bool(_BOOLEAN_CALL.match(name))
    return False


def _operand(masked: str, end: int) -> str:
    """The expression that a ``::`` at ``end`` applies to."""
    start = end = len(masked[:end].rstrip())
    if masked[:end].endswith(")"):
        depth = 0
        while start > 0:
            start -= 1
            depth += {")": 1, "(": -1}.get(masked[start], 0)
            if depth == 0:
                break
        name = re.search(r"[\w.]+\s*\Z", masked[:start])
        if name and name.group().strip().lower() not in _NOT_A_CALL:
            start = name.start()
    else:
        while start > 0 and re.match(r"[\w.]", masked[start - 1]):
            start -= 1
    return masked[start:end]


def _widen_casts(sql: str) -> str:
    masked = _QUOTED.sub(lambda m: "#" * len(m.group()), sql)    # same offsets
    changes = []
    for m in _CAST_OPERATOR.finditer(masked):
        if m.group(2):
            changes.append((m.start(), m.end(), "::numeric(38,0)"))
        elif not _is_boolean(_operand(masked, m.start())):
            changes.append((m.start(), m.end(), "::bigint"))
    for m in _CAST_CALL.finditer(masked):
        call = _call_arguments(masked, m.end())
        if call is None:
            continue
        end = call[1] - 1
        t = _CAST_TYPE.search(masked, m.end(), end)
        if t and t.group(2):
            changes.append((t.start(2), t.end(2), "numeric(38,0)"))
        elif t and not _is_boolean(masked[m.end():t.start()]):
            changes.append((t.start(1), t.end(1), "bigint"))
    for start, end, new in sorted(changes, reverse=True):
        sql = sql[:start] + new + sql[end:]
    return sql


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
        # Java ``stmt.split("\n")`` drops the trailing empty string; Python's keeps
        # it, which together with the ``+= "\n"`` re-add below would double the
        # trailing newline (surfaced by the python-script corpus). _java_split
        # reproduces Java's trailing-empty drop.
        for one_line in _java_split(stmt, "\n"):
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


# --------------------------------------------------------------------------- #
# native DDL conversion: parse + orchestrate (SQLConverter.doParse /           #
# doNativeConversion), plus a V25-specific namespace pre-pass.                 #
# --------------------------------------------------------------------------- #
#
# The DDL subclasses in ``.ddl`` import this module (for do_datatype_conversion
# etc.), so ``.ddl`` is imported lazily inside these functions to avoid a
# circular import at module load.


def _collapse_upper(stmt: str) -> str:
    """Java ``stmt.toUpperCase().replaceAll("\\s+", " ")`` for keyword matching."""
    return re.sub(r"\s+", " ", stmt.upper())


def do_parse(stmt: str, ctx: JobContext):
    """Dispatch one EXPORT_OBJECTS statement to its DDLObj subclass.

    Faithful port of Java ``SQLConverter.doParse``: comment lines go to RawDDL;
    otherwise the first matching keyword (substring of the whitespace-collapsed,
    upper-cased statement) wins, in the Java order. The order is load-bearing but
    non-overlapping — e.g. ``CREATE LOCAL TEMPORARY TABLE`` does not contain the
    substring ``CREATE TABLE``, so temp tables dispatch correctly even though they
    are checked after CreateTableDDL. Anything unmatched is RawDDL (passthrough).
    """
    from .ddl import (
        RawDDL, CreateTableDDL, CommentTableDDL, CommentColumnDDL,
        CreateProjectionDDL, KSafeDDL, CreateTemporaryTableDDL,
        CreateFunctionDDL, AlterTableDDL,
    )

    if stmt.strip().startswith("--"):
        obj = RawDDL(ctx)
    else:
        collapsed = _collapse_upper(stmt)
        if "CREATE TABLE" in collapsed:
            obj = CreateTableDDL(ctx)
        elif "COMMENT ON TABLE" in collapsed:
            obj = CommentTableDDL(ctx)
        elif "COMMENT ON COLUMN" in collapsed:
            obj = CommentColumnDDL(ctx)
        elif "CREATE PROJECTION" in collapsed:
            obj = CreateProjectionDDL(ctx)
        elif "SELECT MARK_DESIGN_KSAFE" in collapsed:
            obj = KSafeDDL(ctx)
        elif "CREATE LOCAL TEMPORARY TABLE" in collapsed:
            obj = CreateTemporaryTableDDL(ctx)
        elif "CREATE FUNCTION" in collapsed:
            obj = CreateFunctionDDL(ctx)
        elif "ALTER TABLE" in collapsed:
            obj = AlterTableDDL(ctx)
        else:
            obj = RawDDL(ctx)

    obj.parse(stmt)
    return obj


# Vertica 25 EXPORT_OBJECTS prefixes every object name with a namespace
# (``default_namespace`` by default): three-part ``ns.schema.table`` (four-part
# ``ns.schema.table.col`` for COMMENT ON COLUMN). The Java original targeted an
# older Vertica with two-part names and does NOT strip it, so the parse regexes in
# the DDL subclasses assume ``schema.table``. This pre-pass normalizes V25 names
# back to two-part. It is the version-sensitive layer (M6 design §6/§8.10).
_NS_DETECT = re.compile(r"CREATE\s+(?:TABLE|PROJECTION)\s+(\w+)\.\w+\.\w+", re.IGNORECASE)


def _detect_source_namespace(stmts: List[str]):
    """Return the V25 namespace prefix, or None for a two-part (pre-V25) dump.

    Self-gating: a pre-V25 dump has only two-part ``CREATE TABLE schema.table``
    names, so nothing matches and stripping is skipped (Java-identical behavior).
    M6b's online path, which knows the namespace from the connection, can strip
    with a known value instead of re-detecting.
    """
    for stmt in stmts:
        m = _NS_DETECT.search(stmt)
        if m:
            return m.group(1)
    return None


def _strip_namespace(stmt: str, ns: str) -> str:
    """Strip the ``<ns>.`` object-name prefix wherever it appears in ``stmt``.

    ``ns`` is a bare identifier; a word-boundary-anchored literal strip turns
    ``CREATE SCHEMA ns.s`` -> ``CREATE SCHEMA s``, ``ns.s.t`` -> ``s.t`` and
    ``ns.s.t.col`` -> ``s.t.col``. In a schema-only EXPORT_OBJECTS dump the
    namespace identifier only ever appears as a dotted name prefix, so this is
    deterministic.
    """
    return re.sub(r"\b" + re.escape(ns) + r"\.", "", stmt)


def do_native_conversion(stmts: List[str], ctx: JobContext) -> List[str]:
    """Convert a list of Vertica DDL statements to target (SynxDB) DDL.

    Port of Java ``SQLConverter.doNativeConversion``, three rounds:
      1. parse each statement into a DDLObj;
      2. (2.1) fix CommentColumnDDL names that still carry a projection ``_suffix``;
         (2.2a) inject each table's distribution key from its projection's
         ``SEGMENTED BY``; (2.2b) remap CommentColumnDDL still on a projection NAME
         to the real table name;
      3. render every object via ``convert()``.

    Deviations from Java (deliberate, M6 design):
      * V25 namespace pre-pass (Java had none; see ``_strip_namespace``).
      * Distribution-key injection is deterministic (``_inject_distribution_keys``):
        Java looped projections and let the last one win, so an UNSEGMENTED
        projection listed after the SEGMENTED super projection would null the key
        (design §8.4). Here the super SEGMENTED projection wins, else the first
        SEGMENTED projection, and UNSEGMENTED projections never clear a found key.
    """
    _dbg(ctx, "doNativeConversion, input stmts [%s]\n", "\n".join(stmts))

    # V25 namespace pre-pass (no-op for a pre-V25 two-part dump).
    ns = _detect_source_namespace(stmts)
    if ns:
        _dbg(ctx, "doNativeConversion, stripping source namespace [%s]\n", ns)
        # Only object names are normalized; comment-only blocks pass through
        # verbatim (so the namespace token inside a '--' comment is left alone).
        stmts = [s if s.strip().startswith("--") else _strip_namespace(s, ns)
                 for s in stmts]

    # Round 1: parse
    ddl_objs = [do_parse(stmt, ctx) for stmt in stmts]

    # Round 2.1: CommentColumnDDL projection-suffix table-name correction
    _adjust_comment_column_suffix(ddl_objs)

    # Round 2.2a: distribution-key injection (deterministic)
    _inject_distribution_keys(ddl_objs)

    # Round 2.2b: CommentColumnDDL projection-name -> real table-name remap
    _remap_comment_column_projection_to_table(ddl_objs)

    # Round 3: convert
    converted = [obj.convert() for obj in ddl_objs]
    _dbg(ctx, "doNativeConversion, output stmts [%s]\n", "\n".join(converted))
    return converted


def _adjust_comment_column_suffix(ddl_objs: List) -> None:
    """Round 2.1: a column comment that Vertica attached to a projection name
    (``..._super``) rather than the real table is de-suffixed when the de-suffixed
    name matches a projection. Faithful port of doNativeConversion round 2.1.
    """
    from .ddl import CreateProjectionDDL, CommentColumnDDL

    projections = [o for o in ddl_objs if isinstance(o, CreateProjectionDDL)]
    for cc in ddl_objs:
        if not isinstance(cc, CommentColumnDDL):
            continue
        schema_table = cc.get_schema_table_name()

        # Already matches a projection name -> leave it (round 2.2b handles remap).
        if any(p.schema_projection_name
               and schema_table.lower() == p.schema_projection_name.lower()
               for p in projections):
            continue

        table_name = cc.table_name or ""
        # Java substring(0, lastIndexOf("_")) throws when there is no "_";
        # treat that as "cannot de-suffix" (deterministic, avoids a crash).
        if "_" not in table_name:
            continue
        new_table = table_name[: table_name.rfind("_")]
        new_schema_table = "%s.%s" % (cc.schema_name, new_table)

        # First projection matching EITHER the de-suffixed name (-> adjust) or the
        # current schema.table as a projection's base table (-> already correct).
        for p in projections:
            if (p.schema_projection_name
                    and new_schema_table.lower() == p.schema_projection_name.lower()):
                cc.table_name = new_table
                break
            if (p.schema_table_name
                    and schema_table.lower() == p.schema_table_name.lower()):
                break


def _inject_distribution_keys(ddl_objs: List) -> None:
    """Round 2.2a: set each CreateTableDDL's distribution key from its projection's
    ``SEGMENTED BY``. Deterministic (M6 design §8.4): the SEGMENTED ``_super``
    projection wins; otherwise the first SEGMENTED projection; an UNSEGMENTED
    projection (segmented_by is None) is never a source and never clears a key.
    """
    from .ddl import CreateTableDDL, CreateProjectionDDL

    for ct in ddl_objs:
        if not isinstance(ct, CreateTableDDL):
            continue
        table_name = (ct.schema_table_name or "").lower()
        chosen = None
        chosen_is_super = False
        for p in ddl_objs:
            if not isinstance(p, CreateProjectionDDL):
                continue
            if not p.schema_table_name or p.schema_table_name.lower() != table_name:
                continue
            if p.segmented_by is None:  # UNSEGMENTED: not a distribution source
                continue
            is_super = bool(p.schema_projection_name) and \
                p.schema_projection_name.lower().endswith("_super")
            if chosen is None or (is_super and not chosen_is_super):
                chosen, chosen_is_super = p.segmented_by, is_super
        if chosen is not None:
            ct.segmented_by = chosen


def _remap_comment_column_projection_to_table(ddl_objs: List) -> None:
    """Round 2.2b: a column comment still written against a projection NAME is
    remapped to the projection's real base table. Faithful port.
    """
    from .ddl import CreateProjectionDDL, CommentColumnDDL

    for p in ddl_objs:
        if not isinstance(p, CreateProjectionDDL) or not p.schema_projection_name:
            continue
        proj_name = p.schema_projection_name
        proj_table = p.schema_table_name
        for cc in ddl_objs:
            if not isinstance(cc, CommentColumnDDL):
                continue
            cc_schema_table = cc.get_schema_table_name()
            if cc_schema_table.lower() == proj_name.lower():
                if proj_table and cc_schema_table.lower() != proj_table.lower():
                    cc.adjust_schema_table_name(proj_table)


# --------------------------------------------------------------------------- #
# python-script conversion (M9)                                               #
#                                                                             #
# Ported from SQLConverter.getTableNames / getVarDef /                        #
# doSchemaMapConversionOnPythonStmt / doPythonElementConversion /             #
# doPythonExtraConversion / doExtraDropPartitionChangeConversion.             #
# Behaviour (including quirks) is kept identical to the Java original; see     #
# the per-function notes.                                                     #
# --------------------------------------------------------------------------- #
def _dbg_tn(ctx: JobContext, fmt: str, *args) -> None:
    if ctx.debug_table_name:
        log_utility.print_run_info_f(fmt, *args)


def _java_split(text: str, sep: str) -> List[str]:
    """Mimic Java ``String.split(literalSep, 0)``: split, then drop *trailing*
    empty strings. (Python's ``str.split`` keeps them.) For an all-empty result
    Java still returns a single ``""`` element, so that case is preserved too.
    """
    parts = text.split(sep)
    while len(parts) > 1 and parts[-1] == "":
        parts.pop()
    return parts


# --------------------------------------------------------------------------- #
# getTableNames: scan SQL text, record create-table and from/into/join tables #
# into ctx. Void (mutates ctx.all_create_table_names / all_data_table_names). #
# --------------------------------------------------------------------------- #
def get_table_names(stmts: List[str], ctx: JobContext) -> None:
    _dbg_tn(ctx, "getTableNames, input stmts [%s]\n", "\n".join(stmts))

    for stmt in stmts:
        _dbg_tn(ctx, "getTableNames, one input stmt [%s]\n", stmt)

        # keep newlines so '--' comments can be skipped up to the next line
        collapsed = java_regex.replace_all(stmt.replace(",", " "), r"[ \f\t]+", " ")
        words = _java_split(collapsed, " ")

        _dbg_tn(ctx, "words: [%s]\n", "|".join(words))

        n = len(words)
        i = 0
        while i < n:
            cur = words[i]

            # SQL inline comment: skip words up to (and including) one ending in '\n'
            if cur.startswith("--"):
                j = i
                while j < n and not words[j].endswith("\n"):
                    j += 1
                if j >= n:
                    break
                j += 1
                i = j
                continue

            if cur.lower() == "create":
                # create table <name>
                if (i + 2) < n and words[i + 1].lower() == "table":
                    create_table_name = words[i + 2]
                    if create_table_name.startswith("--"):
                        j = i + 2
                        while j < n and not words[j].endswith("\n"):
                            j += 1
                        if j >= n:
                            break
                        j += 1
                        create_table_name = words[j]
                        i = j + 1
                    else:
                        i = i + 2 + 1
                    _dbg_tn(ctx, "Save create table name, [%s] \n", create_table_name)
                    ctx.add_one_create_table_name(create_table_name)
                    continue

                # create local temporary table <name>
                if ((i + 4) < n
                        and words[i + 1].lower() == "local"
                        and words[i + 2].lower() == "temporary"
                        and words[i + 3].lower() == "table"):
                    create_table_name = words[i + 4]
                    if create_table_name.startswith("--"):
                        j = i + 4
                        while j < n and not words[j].endswith("\n"):
                            j += 1
                        if j >= n:
                            break
                        j += 1
                        create_table_name = words[j]
                        i = j + 1
                    else:
                        i = i + 4 + 1
                    _dbg_tn(ctx, "Save create local temporary table name, [%s] \n", create_table_name)
                    ctx.add_one_create_table_name(create_table_name)
                    continue

            cur_l = cur.lower()
            if (cur_l == "from" or cur_l == "into" or cur_l.endswith("*/into")
                    or cur_l.endswith("*/from") or cur_l == "join"
                    or cur_l.endswith("*/join")):
                data_table_name = words[i + 1]

                if data_table_name.startswith("--"):
                    j = i + 1
                    while j < n and not words[j].endswith("\n"):
                        j += 1
                    if j >= n:
                        break
                    j += 1
                    data_table_name = words[j]
                    i = j + 1
                else:
                    i = i + 1 + 1

                stripped = re.sub(r"[ \f\t\v]+", "", data_table_name)
                if (data_table_name.strip().lower() != "dual"
                        and "(" not in data_table_name
                        and stripped != ""):
                    # xx.yy, zz: ignore bare names (no schema qualifier)
                    if "." in data_table_name:
                        cleaned = java_regex.replace_first(
                            java_regex.replace_first(data_table_name, r"\).*", ""), r"--.*", "")
                        _dbg_tn(ctx, "Save data table name, [%s], from [%s] \n", cleaned, data_table_name)
                        ctx.add_one_data_table_name(cleaned)
                else:
                    if "%" in data_table_name:
                        var_name = re.sub(r"\s", "", data_table_name).strip()
                        ctx.add_one_data_table_name(var_name)
                continue

            i += 1


def get_var_def(var: str, stmts: List[str], ctx: JobContext) -> str:
    _dbg_tn(ctx, "getVarDef, var [%s], input stmts [%s]\n", var, "\n".join(stmts))

    var_name = java_regex.replace_first(
        java_regex.replace_first(var, r".*%\s*\(", ""), r"\).*", "")

    var_def = r"\s*%s\s*=.*" % var_name
    var_def_header = r"\s*%s\s*=" % var_name

    _dbg_tn(ctx, "getVarDef, search [%s]\n", var_def)

    for stmt in stmts:
        if java_regex.matches(stmt, var_def):
            def_ = (java_regex.replace_all(stmt, var_def_header, "")
                    .replace('"', "").replace("'", "").strip())
            _dbg_tn(ctx, "getVarDef, search [%s], result [%s] \n", var_def, def_)
            return def_

    _dbg_tn(ctx, "getVarDef, search [%s], not find \n", var_def)
    return ""


# --------------------------------------------------------------------------- #
# schema map on python stmts (uses schema_table_name_map, keyed by warehouse)  #
# --------------------------------------------------------------------------- #
def do_schema_map_conversion_on_python_stmt(stmts: List[str], ctx: JobContext) -> List[str]:
    _dbg(ctx, "doSchemaMapConversionOnPythonStmt, input stmts [%s]\n", "\n".join(stmts))

    if not _is_true(ctx.do_schema_map_of_script):
        log_utility.print_run_info_f(
            "doSchemaMapConversionOnPythonStmt, schema map configuration is false, just return.\n")
        return stmts

    converted = [do_schema_map_conversion_one_stmt_on_python_stmt(s, ctx) for s in stmts]
    _dbg(ctx, "doSchemaMapConversionOnPythonStmt, output stmts [%s]\n", "\n".join(converted))
    return converted


@lru_cache(maxsize=None)
def _is_plain_table_name(schema_table_name: str) -> bool:
    """True if the name, used as a regex, matches only itself (in any letter case)."""
    return re.fullmatch(r"\w+\.\w+", schema_table_name, re.ASCII) is not None


def do_schema_map_conversion_one_stmt_on_python_stmt(stmt: str, ctx: JobContext) -> str:
    schema_table_name_map = (ctx.schema_table_name_map or {}).get(ctx.source_warehouse)

    if schema_table_name_map is None:
        log_utility.print_run_info_f(
            "doSchemaMapConversionOneStmtOnPythonStmt, no schema map configured for "
            "source warehouse [%s] \n", ctx.source_warehouse)
        return stmt

    pre_stmt = stmt
    pre_stmt_lower = pre_stmt.lower()
    for schema_table_name, target_schema in schema_table_name_map.items():
        # The map has thousands of (lower-case) names and a line holds a few at most.
        # Two regexes per name and line overflow the cache of ``re``, which then
        # compiles each of them again for every line.
        if schema_table_name not in pre_stmt_lower and _is_plain_table_name(schema_table_name):
            continue

        schema = schema_table_name.split(".")[0]
        table = schema_table_name.split(".")[1]

        from1 = r"(?i)([^\w]+)(%s)\.(%s)([^\w]+)" % (schema, table)
        to1 = "$1%s.$3$4" % target_schema
        stmt_new = java_regex.replace_all(pre_stmt, from1, to1)

        from2 = r"(?i)([^\w]+)(%s)\.(%s)$" % (schema, table)
        to2 = "$1%s.$3" % target_schema
        stmt_new2 = java_regex.replace_all(stmt_new, from2, to2)

        pre_stmt = stmt_new2
        pre_stmt_lower = pre_stmt.lower()

    return pre_stmt


# --------------------------------------------------------------------------- #
# python-element conversion (import/variable/DSN/function renames + connection #
# normalisation to the gethdConn() form)                                      #
# --------------------------------------------------------------------------- #
_PYTHON_ELEMENT_TYPES = ("import-name", "variable-name", "DSN-name", "python-function")


def do_python_element_conversion(input_file_name: str, stmts: List[str], ctx: JobContext) -> List[str]:
    log_utility.print_run_info_f(
        "Python self-code convert [%s]\n", ",".join(_PYTHON_ELEMENT_TYPES))

    python_elements = ctx.python_elements or {}

    # adjust target DSN to the account-specific one, when configured
    to_new = ctx.dest_dsn_name
    if string_utility.is_not_empty_string(to_new):
        for one_element in python_elements.get("DSN-name", []):
            one_element["to"] = "'%s'" % to_new

    converted: List[str] = []
    for stmt in stmts:
        pre_stmt = stmt
        for one_type in _PYTHON_ELEMENT_TYPES:
            for one_element in python_elements.get(one_type, []):
                from_ = one_element["from"]
                to = one_element["to"]
                match_type = one_element["match-type"]
                if match_type.lower() == "string":
                    pre_stmt = pre_stmt.replace(from_, to)
                elif match_type.lower() == "regex":
                    pre_stmt = java_regex.replace_all(pre_stmt, from_, to)
                else:
                    raise ValueError("Invalid match-type, config [%s]" % one_element)
        converted.append(pre_stmt)

    # --- determine whether the script already opens a connection, and collect
    #     the DSN value-variable names used in Exe()/QueryAll() calls -----------
    has_task_position_before_try = False
    has_reached_try = False
    has_get_connection = False
    dsn_val_names = set()

    for one_stmt in converted:
        if one_stmt.strip().startswith("#"):
            continue
        if "gethdConn" in one_stmt:
            has_get_connection = True
            break
        if java_regex.matches(one_stmt.strip(), r"try:\s*"):
            has_reached_try = True
            continue
        if "taskPosition" in one_stmt and not has_reached_try:
            has_task_position_before_try = True
            continue
        if "Exe(" in one_stmt or "QueryAll(" in one_stmt:
            items = one_stmt.split(",")
            if len(items) != 5:
                raise ValueError(
                    "Invalid python codeline [%s], ',' number is not 4." % one_stmt)
            one_dsn = items[2].strip()
            if "vertica" in one_dsn.lower() or "hd" in one_dsn.lower():
                dsn_val_names.add(one_dsn)

    if has_get_connection:
        _dbg(ctx, "File does have gethdConn, file [%s]\n", input_file_name)
        return converted
    _dbg(ctx, "File does not have gethdConn, dsnValNames [%s], file [%s]\n",
         dsn_val_names, input_file_name)

    # --- rewrite: insert conn=""/gethdConn(), and route Exe()/QueryAll() to conn
    get_conn_added = False
    converted2: List[str] = []
    for one_stmt in converted:
        if one_stmt.strip().startswith("#"):
            converted2.append(one_stmt)
            continue

        if java_regex.matches(one_stmt.strip(), r"try:\s*"):
            if not has_task_position_before_try:
                converted2.append('taskPosition=""')
            converted2.append('conn=""')
            converted2.append(one_stmt)
            continue

        line_processed = False
        for dsn_val_name in dsn_val_names:
            if (dsn_val_name != ""
                    and ("%s=" % dsn_val_name) in re.sub(r"\s+", "", one_stmt)):
                heading_spaces = java_regex.replace_first(one_stmt, "%s.*" % dsn_val_name, "")
                items = one_stmt.split("=")
                if not get_conn_added:
                    if len(items) != 2:
                        raise ValueError(
                            "Invalid python codeline [%s], ',' number is not 2." % one_stmt)
                    converted2.append(heading_spaces + "hdRP=%s" % items[1])
                    converted2.append(
                        heading_spaces + "conn=gethdConn(name,hdRP,conn,dates,taskPosition)")
                    get_conn_added = True
                else:
                    converted2.append(heading_spaces + "hdRP=%s" % items[1])
                line_processed = True
                break

        if line_processed:
            continue

        if "Exe(" in one_stmt or "QueryAll(" in one_stmt:
            line_processed = False
            for dsn_val_name in dsn_val_names:
                if dsn_val_name in one_stmt:
                    converted2.append(one_stmt.replace(dsn_val_name, "conn"))
                    line_processed = True
                    break
            if not line_processed:
                converted2.append(one_stmt)
        else:
            converted2.append(one_stmt)

    return converted2


def do_python_extra_conversion(input_file_name: str, stmts: List[str], ctx: JobContext) -> List[str]:
    _dbg(ctx, "doPythonExtraConversion, input: \n [%s] \n", "\n".join(stmts))

    converted: List[str] = []
    for one_stmt in stmts:
        if one_stmt.strip().startswith("#"):
            converted.append(one_stmt)
            continue

        if "MySql_csapdmcfg" in one_stmt and "Exe(" in one_stmt:
            heading_space = java_regex.replace_all(one_stmt, r"\w+.*", "")
            converted.append(heading_space + 'alert_conn=""')
            converted.append(
                heading_space
                + "alert_conn=gethdConn(name, 'MySql_csapdmcfg', alert_conn, dates, taskPosition)")
            converted.append(
                heading_space + "hdExe(hdsql, name, alert_conn, dates, taskPosition)")
        else:
            converted.append(one_stmt)

    _dbg(ctx, "doPythonExtraConversion, output: \n [%s] \n", "\n".join(converted))
    return converted


def do_extra_drop_partition_change_conversion(
        input_file_name: str, stmts: List[str], ctx: JobContext) -> List[str]:
    _dbg(ctx, "doExtraDropPartitionChangeConversion, input: \n [%s] \n", "\n".join(stmts))

    converted: List[str] = []
    for one_stmt in stmts:
        if one_stmt.strip().startswith("#"):
            converted.append(one_stmt)
            continue

        if "drop_partition" in one_stmt:
            inner = one_stmt[one_stmt.index("'''") + 3: one_stmt.rindex("'''")]
            drop_part_param = inner[inner.index("(") + 1: inner.rindex(")")]
            params = drop_part_param.split(",")
            if len(params) != 2:
                raise ValueError("invalid drop_partition stmt: " + one_stmt)
            table_name = params[0].strip().replace("'", "")
            partition_value = params[1].strip().replace("'", "")

            generated_trunc = "alter table %s truncate partition p_%s" % (
                table_name, partition_value)

            output_add_partition = one_stmt.replace("drop_partition", "add_partition")
            output_trunc_partition = (
                one_stmt[0: one_stmt.index("'''") + 3] + generated_trunc + " '''% vars())")

            converted.append(output_add_partition)
            converted.append(output_trunc_partition)
        else:
            converted.append(one_stmt)

    _dbg(ctx, "doExtraDropPartitionChangeConversion, output: \n [%s] \n", "\n".join(converted))
    return converted
