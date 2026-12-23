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
