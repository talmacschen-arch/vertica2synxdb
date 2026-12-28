"""Rewrites that need the structure of the statement: matching parentheses and clauses.

Not in the Java tool. A rule in v2h.json is a regular expression and cannot find the clause
or the parentheses that a function belongs to. A form that is not recognised with certainty
is left as it is; ``conversion_check`` lists it.
"""

import re
from typing import Dict, Iterator, List, NamedTuple, Optional, Tuple

from . import converter

_OPAQUE = re.compile(r"(?P<string>'[^']*')|(?P<comment>--[^\n]*|/\*.*?\*/)|%\(\w+\)s", re.DOTALL)
_SET_OPERATOR = re.compile(r";|\b(?:union|intersect|except|minus)\b", re.IGNORECASE)
_CLAUSE = re.compile(
    r"\b(from|where|group\s+by|having|window|order\s+by|limit|offset|distributed|segmented"
    r"|unsegmented|with\s+(?:no\s+)?data|on\s+commit)\b", re.IGNORECASE)


# --------------------------------------------------------------------------- #
# reading a statement                                                          #
# --------------------------------------------------------------------------- #
def _mask(sql: str) -> str:
    """Same length: strings as ``#``, comments as spaces, ``%(name)s`` as ``_``."""
    def hide(m):
        if m.group("string"):
            return "#" * len(m.group())
        if m.group("comment"):
            return re.sub(r"[^\n]", " ", m.group())
        return "_" * len(m.group())
    return _OPAQUE.sub(hide, sql)


def _close(masked: str, start: int) -> Optional[int]:
    """Offset of the ``)`` for a ``(`` before ``start``."""
    depth = 0
    for i in range(start, len(masked)):
        if masked[i] == "(":
            depth += 1
        elif masked[i] == ")":
            if depth == 0:
                return i
            depth -= 1
    return None


def _open(masked: str, end: int) -> int:
    """Offset of the ``(`` around ``end``, or -1."""
    depth = 0
    for i in range(end - 1, -1, -1):
        if masked[i] == ")":
            depth += 1
        elif masked[i] == "(":
            if depth == 0:
                return i
            depth -= 1
    return -1


def _flat(masked: str) -> str:
    """Same length: everything in parentheses as spaces."""
    out, depth = [], 0
    for ch in masked:
        depth += ch == "("
        out.append(" " if depth and ch != "\n" else ch)
        depth -= ch == ")" and depth > 0
    return "".join(out)


def _split(masked: str, start: int, end: int) -> Iterator[Tuple[int, int]]:
    """The parts between commas, without surrounding spaces."""
    flat = _flat(masked[start:end])
    begin = 0
    for stop in [m.start() for m in re.finditer(",", flat)] + [len(flat)]:
        part = masked[start + begin:start + stop]
        lead = len(part) - len(part.lstrip())
        yield start + begin + lead, start + begin + max(lead, len(part.rstrip()))
        begin = stop + 1


class _Select(NamedTuple):
    start: int
    end: int                                # without trailing spaces and comments
    clauses: Dict[str, Tuple[int, int]]     # name -> start of the name, end of the clause

    def in_select_list(self, position: int) -> bool:
        return all(position < start for start, _end in self.clauses.values())


def _select_around(masked: str, position: int) -> Optional[_Select]:
    """The query that the text at ``position`` belongs to directly."""
    lo = _open(masked, position) + 1
    hi = _close(masked, position)
    hi = len(masked) if hi is None else hi
    flat = _flat(masked[lo:hi])
    for m in _SET_OPERATOR.finditer(flat):
        if lo + m.start() < position:
            flat = " " * m.end() + flat[m.end():]
        else:
            flat = flat[:m.start()]
            break
    selects = [m.start() for m in re.finditer(r"\bselect\b", flat, re.IGNORECASE)
               if lo + m.start() <= position]
    if not selects:
        return None
    end = len(flat.rstrip())
    # a ")" at the end is blank in flat
    end = max(end, len(masked[lo:lo + len(flat)].rstrip()))
    found = [m for m in _CLAUSE.finditer(flat) if m.start() > selects[-1]]
    clauses = {}
    for m, following in zip(found, found[1:] + [None]):
        name = " ".join(m.group(1).lower().split())
        clauses.setdefault(name, (lo + m.start(), lo + (following.start() if following else end)))
    return _Select(lo + selects[-1], lo + end, clauses)


def _grouped(masked: str, start: int, end: int) -> Iterator[Tuple[int, int]]:
    """The expressions of a GROUP BY clause, also those in rollup(), cube(), grouping sets()."""
    for lo, hi in _split(masked, start, end):
        m = re.match(r"(?:rollup|cube|grouping\s+sets)?\s*\(", masked[lo:hi], re.IGNORECASE)
        if m and _close(masked, lo + m.end()) == hi - 1:
            yield from _grouped(masked, lo + m.end(), hi - 1)
        elif lo < hi:
            yield lo, hi


def _group_by(masked: str, select: Optional[_Select]) -> List[Tuple[int, int]]:
    if select is None or "group by" not in select.clauses:
        return []
    start, end = select.clauses["group by"]
    return list(_grouped(masked, start + re.match(r"group\s+by", masked[start:], re.I).end(), end))


def _calls(masked: str, name: str) -> List["re.Match"]:
    """Calls of ``name``, from right to left: changing one keeps the offsets of the others."""
    return list(re.finditer(r"(?<![\w.])(?:%s)\s*\(" % name, masked, re.IGNORECASE))[::-1]


# --------------------------------------------------------------------------- #
# before the rules                                                             #
# --------------------------------------------------------------------------- #
def rewrite_strcat(sql: str) -> str:
    """``strcat(...) over (partition by a order by b)`` returns one row per partition: it
    becomes ``string_agg`` with ``group by a``. The rules drop the partition."""
    for m in _calls(_mask(sql), "strcat"):
        masked = _mask(sql)
        close = _close(masked, m.end())
        over = close and re.match(r"\s*over\s*\(", masked[close + 1:], re.IGNORECASE)
        if not over:
            continue
        window = close + 1 + over.end()
        window_close = _close(masked, window)
        if window_close is None:
            continue
        argument, separator = sql[m.end():close], "', '"
        using = re.search(r"\s+using\s+parameters\s+separator\s*=\s*(#+)\s*\Z",
                          masked[m.end():close], re.IGNORECASE)
        if using:
            argument, separator = argument[:using.start()], argument[slice(*using.span(1))]
        elif re.search(r"\busing\s+parameters\b", masked[m.end():close], re.IGNORECASE):
            continue
        parts = re.match(r"\s*(?:partition\s+by\b(.*?))?(\border\s+by\b.*)?\Z",
                         _flat(masked[window:window_close]), re.IGNORECASE | re.DOTALL)
        if parts is None:
            continue
        text = sql[window:window_close]
        partition = ""
        if parts.group(1):
            # A constant does not divide the rows, and GROUP BY 1 would mean the first column.
            partition = ", ".join(
                sql[lo:hi] for lo, hi in _split(masked, window + parts.start(1), window + parts.end(1))
                if not re.match(r"(?:[\d.]+|#+|null)\Z", masked[lo:hi], re.IGNORECASE))
        order = " " + text[slice(*parts.span(2))].strip() if parts.group(2) else ""

        select = _select_around(masked, m.start())
        if partition and select and "from" in select.clauses and select.in_select_list(m.start()) \
                and "group by" not in select.clauses:
            behind = [start for name, (start, _end) in select.clauses.items()
                      if name not in ("from", "where")]
            at = len(masked[:min(behind + [select.end])].rstrip())
            sql = sql[:at] + " group by " + partition + sql[at:]
        sql = "%sstring_agg(%s, %s%s)%s" % (
            sql[:m.start()], argument, separator, order, sql[window_close + 1:])
    return sql


# --------------------------------------------------------------------------- #
# after the rules                                                              #
# --------------------------------------------------------------------------- #
def rewrite(sql: str) -> str:
    for step in (_null_columns, _name_strsplit_column, _seconds, _boolean_max_min, _group_by_constant,
                 _grouping_id, _merge):
        sql = step(sql)
    return sql


def _null_columns(sql: str) -> str:
    """``null as x`` gets the type varchar, for the columns of a new table (the Java rule).

    Not where the target finds the type itself: there varchar would be a mismatch.
    """
    masked = _mask(sql)
    for m in reversed(list(re.finditer(r"(?<![\w.])null(?=\s+as\s+[^,\s])", masked))):
        before = masked[:m.start()]
        if not re.search(r"\b(?:is|not)\s+\Z|\bcast\s*\(\s*\Z", before, re.IGNORECASE) \
                and not _null_has_type(masked, m.start()):
            sql = sql[:m.end()] + "::varchar" + sql[m.end():]
    return sql


def _null_has_type(masked: str, position: int) -> bool:
    """True if the null is a column of an INSERT, or of a UNION where another query has a value."""
    lo = _open(masked, position) + 1
    hi = _close(masked, position)
    flat = _flat(masked[lo:len(masked) if hi is None else hi])
    start = flat.rfind(";", 0, position - lo) + 1
    end = flat.find(";", position - lo)
    end = len(flat) if end < 0 else end
    stops = [m.start() for m in _SET_OPERATOR.finditer(flat, start, end)] + [end]

    queries, own, number = [], None, None
    for begin, stop in zip([start] + stops, stops):
        select = _select_around(masked, lo + max(begin, stop - 1))
        items = _select_items(masked, select) if select else None
        if begin <= position - lo < stop:
            number = next((i for i, (s, e) in enumerate(items or []) if s <= position < e), None)
            own = select
        queries.append(items)
    if number is None:
        return False
    if len(queries) > 1:
        return any(items and number < len(items)
                   and not re.match(r"null(?:\s+(?:as\s+)?\w+)?\Z", masked[slice(*items[number])], re.I)
                   for items in queries if items is not None)
    if lo or not re.match(r"\s*insert\b", flat[start:], re.IGNORECASE):
        return False
    # DISTINCT and GROUP BY need a type at once
    if re.match(r"select\s+distinct\b", masked[own.start:], re.IGNORECASE):
        return False
    alias = re.match(r"null\s+as\s+(\S+)", masked[position:]).group(1).lower()
    return not {str(number + 1), alias} & {
        masked[s:e].lower() for s, e in _group_by(masked, own)}


def _select_items(masked: str, select: _Select) -> Optional[List[Tuple[int, int]]]:
    """The columns; None if a ``*`` makes their numbers unknown."""
    start = select.start + re.match(
        r"select(?:\s+(?:distinct|all)\b)?", masked[select.start:], re.IGNORECASE).end()
    end = min([s for s, _end in select.clauses.values()] + [select.end])
    items = list(_split(masked, start, end))
    if any(re.match(r"(?:\w+\.)*\*\Z", masked[s:e]) for s, e in items):
        return None
    return items


def _name_strsplit_column(sql: str) -> str:
    """A rule turns strsplit into unnest. Without an alias the column would lose its name."""
    masked = _mask(sql)
    for m in _calls(masked, r"unnest\s*\(\s*string_to_array"):
        inner = _close(masked, m.end())
        outer = inner and _close(masked, inner + 1)
        column = re.match(r"\s*(?:\w+\.)*(\w+)\s*,", sql[m.end():])
        if not outer or not column:
            continue
        select = _select_around(masked, m.start())
        if select and select.in_select_list(m.start()) \
                and re.match(r"\s*(?:,|\)|\Z|from\b)", masked[outer + 1:], re.IGNORECASE):
            sql = sql[:outer + 1] + " as " + column.group(1) + sql[outer + 1:]
    return sql


def _seconds(sql: str) -> str:
    """``(timestamp - timestamp) second``; the rules know only simple arguments."""
    masked = _mask(sql)
    for m in reversed(list(re.finditer(r"\)\s*second\b(?!\s*[(.])", masked, re.IGNORECASE))):
        start = _open(masked, m.start())
        if start < 0:
            continue
        before = re.search(r"[\w.]+\s*\Z", masked[:start])
        if before and before.group().strip().lower() not in converter._NOT_A_CALL:
            continue
        value = masked[start + 1:m.start()]
        if "-" in _flat(value) and re.search(r"\bto_timestamp\s*\(|::\s*timestamp\b", value, re.I):
            sql = "%sextract(epoch from %s)%s" % (
                sql[:start], sql[start:m.start() + 1], sql[m.end():])
            masked = _mask(sql)
    return sql


def _boolean_max_min(sql: str) -> str:
    masked = _mask(sql)
    for m in _calls(masked, "max|min"):
        close = _close(masked, m.end())
        if close is not None and converter._is_boolean(masked[m.end():close]):
            name = "bool_or(" if m.group()[:3].lower() == "max" else "bool_and("
            sql = sql[:m.start()] + name + sql[m.end():]
    return sql


def _group_by_constant(sql: str) -> str:
    """The target rejects a plain constant in GROUP BY, but not an expression."""
    masked = _mask(sql)
    for m in reversed(list(re.finditer(r"\bgroup\s+by\b", masked, re.IGNORECASE))):
        for start, end in reversed(_group_by(masked, _select_around(masked, m.start()))):
            if re.match(r"(?:#+|null)\Z", masked[start:end], re.IGNORECASE):
                sql = sql[:end] + "::varchar" + sql[end:]
    return sql


def _grouping_id(sql: str) -> str:
    """Without arguments it means all expressions of the GROUP BY clause."""
    masked = _mask(sql)
    for m in _calls(masked, "grouping_id|grouping"):
        close = _close(masked, m.end())
        if close is None:
            continue
        arguments = sql[m.end():close]
        if not masked[m.end():close].strip():
            spans = _group_by(masked, _select_around(masked, m.start()))
            if not spans or any(masked[s:e].isdigit() for s, e in spans):
                continue
            # one of each, in order
            arguments = ", ".join(dict.fromkeys(sql[s:e] for s, e in spans))
        sql = sql[:m.start()] + "grouping(" + arguments + sql[close:]
    return sql


_MERGE = re.compile(
    r"\s*merge\s+into\s+(?P<into>(?P<table>[\w.\"$]+)(?:\s+(?:as\s+)?(?P<alias>(?!using\b)\w+))?)"
    r"\s+using\b(?P<source>.*?)\bon\b(?P<condition>.*?)(?=\bwhen\s+(?:not\s+)?matched\b)",
    re.IGNORECASE | re.DOTALL)
_WHEN = re.compile(r"\bwhen\s+(not\s+)?matched\b", re.IGNORECASE)


def _merge(sql: str) -> str:
    """MERGE as UPDATE and INSERT in one string, which the driver runs in one transaction.

    Only the plain form. The INSERT runs after the UPDATE, so the UPDATE must not change what
    the INSERT looks at: the columns of the join condition, or the target read as a source.
    """
    if not re.match(r"\s*(?:(?:--[^\n]*|/\*.*?\*/)\s*)*merge\b", sql, re.IGNORECASE | re.DOTALL):
        return sql
    masked = _mask(sql)
    plain = "".join(" " if m == " " else c for c, m in zip(sql, masked))   # no comments
    masked = re.sub(r"[\s;]+\Z", "", masked)
    flat = _flat(masked)
    m = _MERGE.match(flat)
    if not m or ";" in flat:
        return sql

    def text(name):
        return plain[slice(*m.span(name))].strip()

    into, source, condition = text("into"), text("source"), text("condition")
    table = text("table").rsplit(".", 1)[-1]
    if re.search(r"(?<!\w)%s(?!\w)" % re.escape(table), source, re.IGNORECASE):
        return sql

    whens = list(_WHEN.finditer(flat))
    update = insert = None
    for when, end in zip(whens, [w.start() for w in whens[1:]] + [len(flat)]):
        if when.group(1):
            if insert:
                return sql
            insert = _merge_insert(plain, masked, when.end(), end)
        else:
            if update:
                return sql
            update = _merge_update(plain, masked, flat, when.end(), end)
            if update and any(re.search(r"(?<!\w)%s(?!\w)" % re.escape(column), condition, re.I)
                              for column, _value in update):
                return sql
        if not (insert if when.group(1) else update):
            return sql

    statements = []
    if update:
        statements.append("update %s\nset %s\nfrom %s\nwhere %s" % (
            into, ", ".join("%s = %s" % one for one in update), source, condition))
    if insert:
        columns, values = insert
        statements.append(
            "insert into %s%s\nselect %s\nfrom %s\nwhere not exists (select 1 from %s\nwhere %s\n)" % (
                text("table"), columns, values, source, into, condition))
    return ";\n".join(statements) + " "


def _merge_update(plain, masked, flat, start, end) -> Optional[List[Tuple[str, str]]]:
    head = re.compile(r"\s*then\s+update\s+set\b", re.IGNORECASE).match(flat, start, end)
    if not head or re.search(r"\bwhere\b", flat[head.end():end], re.IGNORECASE):
        return None
    assignments = []
    for lo, hi in _split(masked, head.end(), end):
        one = re.match(r"(?:\w+\.)*(\w+)\s*=", masked[lo:hi])
        if not one:
            return None
        assignments.append((plain[lo + one.start(1):lo + one.end(1)],
                            plain[lo + one.end():hi].strip()))
    return assignments


def _merge_insert(plain, masked, start, end) -> Optional[Tuple[str, str]]:
    head = re.compile(r"\s*then\s+insert\s*(\()?", re.IGNORECASE).match(masked, start, end)
    if not head:
        return None
    columns, at = "", head.end()
    if head.group(1):
        close = _close(masked, at)
        if close is None:
            return None
        columns = " (%s)" % ", ".join(
            re.sub(r"\A(?:\w+\.)+", "", plain[lo:hi]) for lo, hi in _split(masked, at, close))
        at = close + 1
    values = re.compile(r"\s*values\s*\(", re.IGNORECASE).match(masked, at, end)
    close = _close(masked, values.end()) if values else None
    if close is None or masked[close + 1:end].strip():
        return None
    return columns, plain[values.end():close].strip()
