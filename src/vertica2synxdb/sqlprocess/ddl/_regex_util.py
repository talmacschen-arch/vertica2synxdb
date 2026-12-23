"""Shared regex helpers for the DDL classes."""

import re


def sub_first(pattern, repl, s):
    """Java String.replaceFirst with a LITERAL replacement.

    Uses a function replacement so backslashes and ``\\g``/``$`` sequences in
    ``repl`` are not interpreted as group references (the generated clauses
    contain parentheses and other regex-special text).
    """
    return pattern.sub(lambda _m: repl, s, count=1)


_GAP = r"(?:\s|/\*.*?\*/|--[^\n]*\n)"
_AS_SELECT = re.compile(r"\bas\s+select\b", re.IGNORECASE)  # Java: lower case only
# The other ways to write it: AS (SELECT ...), AS WITH ..., AS /*+hint*/ SELECT.
# Anchored to the table header, because "x AS (SELECT" is also how any CTE looks.
_AS_OTHER_QUERY = re.compile(
    r"\bcreate\s+(?:local\s+temporary\s+)?table\s+(?:if\s+not\s+exists\s+)?"
    r"(?:%\(\w+\)s|[^\s(])+"                       # name, may hold %(VAR)s
    + _GAP + r"*(?:\([^()]*\)" + _GAP + r"*)?"   # optional column names
    r"\b(?P<as>as)\b(?!\s+select\b)(?:" + _GAP + r"|\()*(?:select|with)\b",
    re.IGNORECASE | re.DOTALL)


# Where Vertica stores the rows: [ORDER BY cols] SEGMENTED BY hash(cols) ALL NODES or
# UNSEGMENTED ALL NODES. The ORDER BY is only taken along when it directly precedes them,
# so the one of a window function or of the query itself stays.
_SEGMENTATION = re.compile(
    r"(?:\bORDER\s+BY\s+[\w.,\s]+)?\b(?:SEGMENTED\s+BY\s+hash\s*\((?P<key>[^)]+)\)\s+ALL\s+NODES"
    r"|UNSEGMENTED\s+ALL\s+NODES)(?:\s+KSAFE\b(?:\s+\d+)?)?", re.IGNORECASE)
# Sort order of a table defined by its columns; it follows the column list.
_TABLE_ORDER_BY = re.compile(
    r"^(?P<head>[^;]*?\)(?:\s*ON\s+COMMIT\s+\w+\s+ROWS)?\s*)ORDER\s+BY\s+[\w.,\s]+?"
    r"(?=\s*(?:\bPARTITION\b|;|\Z))", re.IGNORECASE)


def remove_segmentation(stmt):
    """Drop Vertica's sort order and segmentation from a CREATE TABLE. Returns the
    statement and the segmentation key (None if there is none)."""
    m = _SEGMENTATION.search(stmt)
    if m:
        return stmt[:m.start()] + stmt[m.end():], m.group("key")
    if not is_as_query(stmt):
        stmt = _TABLE_ORDER_BY.sub(lambda m: m.group("head"), stmt, count=1)
    return stmt, None


def is_as_query(stmt):
    return bool(_AS_SELECT.search(stmt) or _AS_OTHER_QUERY.search(stmt))


def move_before_as_query(clauses, stmt):
    """For CREATE TABLE ... AS <query>: move ``clauses`` from wherever they were added
    to just before AS. Any other statement is returned unchanged."""
    other = _AS_OTHER_QUERY.search(stmt.replace(clauses, "") if clauses else stmt)
    if not other and not _AS_SELECT.search(stmt):
        return stmt
    if clauses:
        stmt = stmt.replace(clauses, "")
    if other:
        pos = other.start("as")
        return "%s %s %s" % (stmt[:pos], clauses, stmt[pos:])
    return sub_first(_AS_SELECT, " %s as select " % clauses, stmt)
