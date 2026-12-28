"""Post-conversion check for the python job: what still needs a human.

Not in the Java tool. The job only converts SQL written as ``verticasql`` /
``verticasql_check`` with a ``'''`` string; anything else used to pass through
unchanged while the script was reported as PASS. This check lists

  * SQL strings in the source script that were not converted,
  * Vertica-only syntax left in the converted script,
  * the word boundary ``\\b`` in a regular expression, and
  * ``::numeric(p,s)::text`` values that are sorted or compared: as text '9.00' is
    greater than '10.00', so the SQL runs but the result can be wrong. A rule in v2h.json
    adds the ``::text``. A column alias is followed within one SQL string; ``ORDER BY 2``
    and tables written by another string are not, and
  * types that the target does not convert by itself, such as a varchar column compared with a
    number. Only for columns whose type is known: from a CREATE TABLE in the script, or from
    the column-datatype-file, and
  * temporary tables without a distribution key: the target then takes the first column or
    distributes at random, and joins have to move the rows.

It is a fixed set of patterns and only reports: it never changes the output or the
job result. SQL assembled from fragments (``"... from " + table``) is recognised only
if a fragment starts like a statement.
"""

import re
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

__all__ = ["Finding", "find_mixed_types", "find_numeric_text_order", "find_unconverted_sql",
           "find_undistributed_temp_tables", "find_vertica_leftovers"]


class Finding(NamedTuple):
    line: int   # 1-based
    kind: str
    text: str


# A comment, or a string literal (group "body"); leftmost match wins, so quotes in
# comments and '#' in strings are not misread.
_TOKEN = re.compile(
    r"#[^\n]*"
    r"|(?P<q>'''|\"\"\"|'|\")(?P<body>(?:\\.|(?!(?P=q)).)*?)(?:(?P=q)|\Z)",
    re.DOTALL)
_SQL_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)

_SQL_START = re.compile(
    r"\s*(?:"
    r"select\s.*?\sfrom\s|select\s+\w+\s*\("
    r"|insert\s+into\s|update\s+\S+\s+set\s|delete\s+from\s|merge\s+into\s"
    r"|create\s+(?:or\s+replace\s+)?(?:(?:local|global)\s+)?(?:temp(?:orary)?\s+)?"
    r"(?:table|view|projection|schema|function)\s"
    r"|(?:drop|alter)\s+(?:table|view|projection|schema)\s|truncate\s+table\s"
    r"|with\s+\w+\s+as\s*\(|copy\s+\S+.*?\sfrom\s|export\s+to\s"
    r")", re.IGNORECASE | re.DOTALL)

# Inside string literals of the converted script.
_SQL_LEFTOVERS = re.compile(
    r"\b(?:un)?segmented\s+(?:by|all)\b|\bksafe\b|\bcreate\s+projection\b"
    r"|\bsysdate\b|\bat\s+epoch\b|\bexport\s+to\b|\blimit\s+\d+\s+over\s*\("
    r"|\bv_(?:catalog|monitor)\."
    r"|\bcreate\b[^;(]*\btable\s+(?:if\s+not\s+exists\s+)?\S+\s+like\b"
    r"|\bmerge\s+into\b|\bgrouping(?:_id)?\s*\(\s*\)|\)\s*second\b(?!\s*[(.])"
    r"|\b(?:getdate|ifnull|isnull|zeroifnull|nullifzero|datediff|timestampdiff|listagg"
    r"|strcat|strsplit|analyze_statistics|analyze_constraints|swap_partitions_between_tables"
    r"|move_partitions_to_table|copy_partitions_to_table|drop_partitions|copy_table"
    r"|purge_table|purge_partition|make_ahm_now)\s*\(",
    re.IGNORECASE)
# \b is a backspace on the target and \B a backslash: the pattern does not match, without an error.
_WORD_BOUNDARY = re.compile(r"\bregexp_\w+\s*\([^;]{0,200}?'[^'\n]*?\\b", re.IGNORECASE)
_CONNECTION_LEFTOVERS = re.compile(
    r"\bvsql\s+-|\bdsn\s*=\s*vertica\w*", re.IGNORECASE)

# Outside string literals and comments.
_CODE_LEFTOVERS = re.compile(r"\bvertica_python\b|\bverticasql\b", re.IGNORECASE)

# A number that is text on the target, unless it is cast again.
_NUMERIC_TEXT = re.compile(r"::\s*numeric\s*\([\d\s,]*\)\s*::\s*text\b", re.IGNORECASE)
_CAST_AGAIN = re.compile(r"\s*::\s*(?!text\b|varchar\b|char\b)", re.IGNORECASE)
_SQL_STRING = re.compile(r"'[^']*'")
_QUERY_START = re.compile(
    r"\s*(?:select|with|insert|create|update|delete|merge)\b", re.IGNORECASE)
_CLAUSE = re.compile(
    r"\b(select|from|where|on|having|limit|union|set|values|(?:group|order|partition)\s+by)\b",
    re.IGNORECASE)
_COMPARED_RIGHT = re.compile(r"\s*(<=|>=|<>|!=|<|>|=|(?:not\s+)?(?:between|in)\b)", re.IGNORECASE)
_COMPARED_LEFT = re.compile(
    r"(<=|>=|<>|!=|<|>|=|\bbetween\b(?:[^;]*\band\b)?)\s*[\w.\"]*\s*$", re.IGNORECASE)
_ALIAS = re.compile(
    r"(?:\s+else\s+\S+)?(?:\s+end\b)?\s*"
    r"(?:\bas\s+\"?(\w+)|\b(?!from\b|end\b|else\b|when\b)([a-z_]\w*)\s*(?=,|\bfrom\b|$))",
    re.IGNORECASE)
_ORDERED_CALLS = {"max", "min", "greatest", "least"}
# Before "(": the value inside is also the value of the whole expression.
_SAME_VALUE = {"", "coalesce", "nvl", "nvl2", "ifnull", "nullif", "decode", "vt_decode",
               "distinct", "select", "by", "where", "on", "having", "and", "or", "not",
               "when", "then", "else", "between"}


def _one_line(text: str, limit: int = 80) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def _blank(text: str) -> str:
    """Same length and line breaks, no other content (keeps offsets valid)."""
    return re.sub(r"[^\n]", " ", text)


def _line_at(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def find_unconverted_sql(source_lines: Sequence[str],
                         converted_ranges: Sequence[Tuple[int, int]]) -> List[Finding]:
    """SQL strings outside ``converted_ranges`` (1-based, inclusive line ranges)."""
    text = "\n".join(source_lines)
    findings = []
    for m in _TOKEN.finditer(text):
        if m.group("q") is None:
            continue
        sql = _SQL_COMMENT.sub(" ", m.group("body"))
        if not _SQL_START.match(sql + " "):
            continue
        line = _line_at(text, m.start())
        if not any(start <= line <= end for start, end in converted_ranges):
            findings.append(Finding(line, "SQL not converted", _one_line(sql)))
    return findings


def find_vertica_leftovers(converted_lines: Sequence[str]) -> List[Finding]:
    """Vertica-only syntax in the converted script."""
    # one element may hold several physical lines
    text = "\n".join(converted_lines)
    findings = []

    def scan(pattern, where, base, kind="Vertica syntax left"):
        for hit in pattern.finditer(where):
            findings.append(Finding(
                _line_at(text, base + hit.start()), kind, _one_line(hit.group())))

    code = text
    for m in _TOKEN.finditer(text):
        code = code[:m.start()] + _blank(m.group()) + code[m.end():]
        if m.group("q") is not None:
            body = _SQL_COMMENT.sub(lambda c: _blank(c.group()), m.group("body"))
            scan(_SQL_LEFTOVERS, body, m.start("body"))
            scan(_WORD_BOUNDARY, body, m.start("body"),
                 "Regex \\b is not a word boundary on the target")
            scan(_CONNECTION_LEFTOVERS, m.group("body"), m.start("body"))
    scan(_CODE_LEFTOVERS, code, 0)
    return sorted(findings)


def _flat(sql: str) -> str:
    """``sql`` with everything in parentheses blanked."""
    out, depth = [], 0
    for ch in sql:
        depth += ch == "("
        out.append(" " if depth else ch)
        depth -= ch == ")" and depth > 0
    return "".join(out)


def _enclosing(sql: str, start: int, end: int) -> Tuple[int, int]:
    """Bounds of the parentheses, or else of the statement, around ``sql[start:end]``."""
    depth, lo = 0, start - 1
    while lo >= 0 and not (depth == 0 and sql[lo] in "(;"):
        depth += {")": 1, "(": -1}.get(sql[lo], 0)
        lo -= 1
    depth, hi = 0, end
    while hi < len(sql) and not (depth == 0 and sql[hi] in ");"):
        depth += {"(": 1, ")": -1}.get(sql[hi], 0)
        hi += 1
    return lo, hi


class _Use(NamedTuple):
    how: Optional[str]                    # where it is sorted or compared
    alias: Optional[str]                  # its column alias ...
    query: Optional[Tuple[int, int]]      # ... and the query that defines it


def _use_of(sql: str, start: int, end: int) -> _Use:
    """Follow the value at ``sql[start:end]`` outwards to the end of its query."""
    how = None
    while True:
        lo, hi = _enclosing(sql, start, end)
        left, right = _flat(sql[lo + 1:start]), _flat(sql[end:hi])
        if _CAST_AGAIN.match(right):
            return _Use(how, None, None)
        clauses = _CLAUSE.findall(left)
        clause = " ".join(clauses[-1].lower().split()) if clauses else ""
        if how is None:
            compared = _COMPARED_RIGHT.match(right)
            if compared is None and clause != "set":  # "set a = ..." assigns
                compared = _COMPARED_LEFT.search(left)
            if compared:
                how = "comparison"
            elif clause == "order by":
                how = "order by"
        if lo < 0 or sql[lo] == ";" or _QUERY_START.match(left):
            m = _ALIAS.match(right) if clause == "select" else None
            return _Use(how, m and (m.group(1) or m.group(2)), (lo + 1, hi))
        word = re.search(r"(\w*)\s*$", sql[:lo])
        name = word.group(1).lower()
        if name in _ORDERED_CALLS:
            how = how or name
        elif name == "in":
            return _Use(how or "comparison", None, None)
        elif name not in _SAME_VALUE:
            return _Use(how, None, None)  # an argument; the result is another value
        start, end = word.start() if name in _ORDERED_CALLS else lo, hi + 1


def _numeric_text_uses(sql: str) -> List[Tuple[int, int, str]]:
    """(start, end, how) of each sorted or compared numeric text value, or its alias."""
    sql = _SQL_STRING.sub(lambda s: "'" + re.sub(r"[^\n]", "#", s.group()[1:-1]) + "'", sql)
    found = []
    aliases: Set[Tuple[str, Tuple[int, int]]] = set()
    for m in _NUMERIC_TEXT.finditer(sql):
        use = _use_of(sql, m.start(), m.end())
        if use.how:
            found.append((m.start(), m.end(), use.how))
        if use.alias and use.query:
            aliases.add((use.alias.lower(), use.query))
    for alias, (lo, hi) in aliases:
        inserted = re.match(r"\s*insert\b", sql[lo:hi], re.IGNORECASE)
        for m in re.finditer(r"(?<![\w.:])(?:\w+\.)?%s\b(?!\s*[.(])" % re.escape(alias),
                             sql, re.IGNORECASE):
            use = _use_of(sql, m.start(), m.end())
            # In its own query the alias is visible in ORDER BY only; elsewhere there the
            # name is a source column. After INSERT the type is that of the target column.
            visible = (use.how == "order by" and use.query == (lo, hi)
                       if lo <= m.start() < hi else not inserted)
            if use.how and visible:
                found.append((m.start(), m.end(), use.how))
    return sorted(set(found))


def find_numeric_text_order(converted_lines: Sequence[str]) -> List[Finding]:
    """``::numeric(p,s)::text`` values that are sorted or compared as text."""
    text = "\n".join(converted_lines)
    findings = []
    for token in _TOKEN.finditer(text):
        if token.group("q") is None or not _NUMERIC_TEXT.search(token.group("body")):
            continue
        body = _SQL_COMMENT.sub(lambda c: _blank(c.group()), token.group("body"))
        for start, end, how in _numeric_text_uses(body):
            findings.append(Finding(
                _line_at(text, token.start("body") + start),
                "Number sorted or compared as text (%s)" % how,
                _one_line(body[max(0, start - 30):end + 20])))
    return findings


_CREATE_TABLE = re.compile(r"\bcreate\b[^;()']*\btable\b[^;()']*\(", re.IGNORECASE)
_TYPE_CLASSES = (
    ("text", re.compile(r"_?(?:varchar|char|bpchar|text|character|long\s+varchar|nvarchar)\d*\b", re.I)),
    ("number", re.compile(r"(?:big|small|tiny)?int(?:eger|\d)?\b|numeric\b|number\b|decimal\b"
                          r"|float\d?\b|double\b|real\b|money\b", re.I)),
    ("time", re.compile(r"timestamp|datetime\b|smalldatetime\b", re.I)),
    ("date", re.compile(r"date\b", re.I)))
_COLUMN = r"(?<![\w.:'$])(?:\w+\.)*(?P<%s>[a-z_]\w*)(?!\s*(?:\(|::)|[\w.])"
_NUMBER = r"(?<![\w.:'])(?P<%s>\d+(?:\.\d+)?)(?![\w.]|\s*::)"
_VALUE = r"(?:" + _COLUMN + r"|" + _NUMBER + r")"
_PAIR = re.compile(
    _VALUE % ("a", "m") + r"\s*(?P<op><=|>=|<>|!=|\|\||[-+*/<>=]|(?:not\s+)?in\s*\(|between\b)\s*-?\s*"
    r"(?=(?:" + _VALUE % ("b", "n") + r"|(?P<call>(?:rank|dense_rank|row_number|count)\s*\()))",
    re.IGNORECASE)
_CASE_OF_NUMBERS = re.compile(
    r"\b(?:where|and|or|not|having)[\s(]+(case\b(?:(?!\bcase\b|\bend\b).)*?\bthen\s+\d+\s"
    r"(?:(?!\bcase\b|\bend\b).)*\bend\b)[\s)]*(?:\Z|;|(?:and|or|group|order|having|limit|union)\b)",
    re.IGNORECASE | re.DOTALL)


def _type_class(datatype: str) -> Optional[str]:
    return next((name for name, p in _TYPE_CLASSES if p.match(datatype.strip())), None)


def _hide_strings(sql: str) -> str:
    return _SQL_STRING.sub(lambda s: "'" + re.sub(r"[^\n]", "#", s.group()[1:-1]) + "'", sql)


def _column_types(bodies: Sequence[str], datatypes: Dict[str, str]) -> Dict[str, str]:
    """Column name -> type class. A name with different types is left out."""
    found: Dict[str, Set[Optional[str]]] = {}
    for body in bodies:
        for m in _CREATE_TABLE.finditer(body):
            _lo, hi = _enclosing(body, m.end(), m.end())
            # no parentheses left, so every comma is between two columns
            for column in _flat(body[m.end():hi]).split(","):
                one = re.match(r"\s*\"?(\w+)\"?\s+(\w.*)", column, re.DOTALL)
                if one and _type_class(one.group(2)):
                    found.setdefault(one.group(1).lower(), set()).add(_type_class(one.group(2)))
    for name, datatype in datatypes.items():
        found.setdefault(name.lower(), {_type_class(datatype)})
    return {name: next(iter(types)) for name, types in found.items()
            if len(types) == 1 and None not in types}


def _mixed(operator: str, a: Optional[str], b: Optional[str]) -> bool:
    """No such operator on the target."""
    if a is None or b is None:
        return False
    if operator == "||":
        return a != "text" and b != "text"
    if operator in ("*", "/"):
        return "text" in (a, b)
    if operator in ("+", "-"):
        return {a, b} in ({"text", "number"}, {"time", "number"})
    return a != b and {a, b} != {"date", "time"}


def find_mixed_types(converted_lines: Sequence[str],
                     datatypes: Optional[Dict[str, str]] = None) -> List[Finding]:
    """Types that Vertica converts by itself and the target does not."""
    text = "\n".join(converted_lines)
    strings = [(token.start("body"), _hide_strings(
        _SQL_COMMENT.sub(lambda c: _blank(c.group()), token.group("body"))))
        for token in _TOKEN.finditer(text) if token.group("q") is not None]
    types = _column_types([body for _start, body in strings], datatypes or {})
    findings = []

    def class_of(m, column, number):
        return "number" if m.group(number) else types.get((m.group(column) or "").lower())

    for base, body in strings:
        hits = [m.span(1) for m in _CASE_OF_NUMBERS.finditer(body)]
        at = 0
        while True:
            m = _PAIR.search(body, at)
            if m is None:
                break
            # the right side can be the left side of the next pair
            at = m.end() if m.end() > m.start() else m.end() + 1
            a = class_of(m, "a", "m")
            b = "number" if m.group("call") else class_of(m, "b", "n")
            if not _mixed(m.group("op"), a, b):
                continue
            if m.group("op") == "=":        # "set a = 1" assigns
                lo, _hi = _enclosing(body, m.start(), m.end())
                clauses = _CLAUSE.findall(_flat(body[lo + 1:m.start()]))
                if clauses and clauses[-1].lower() == "set":
                    continue
            hits.append((m.start(), max(m.end("b"), m.end("n"), m.end("call"))))
        for start, end in sorted(hits):
            findings.append(Finding(
                _line_at(text, base + start), "Types that the target does not mix",
                _one_line(text[base + start:base + end])))
    return findings


_TEMP_TABLE = re.compile(
    r"\bcreate\s+(?:(?:local|global)\s+)?temp(?:orary)?\s+table\s+(?:if\s+not\s+exists\s+)?"
    r"(?:[\w.\"$]|%\(\w+\)s)+(?=[\s(])", re.IGNORECASE)


def find_undistributed_temp_tables(converted_lines: Sequence[str]) -> List[Finding]:
    """CREATE TEMPORARY TABLE without DISTRIBUTED. A table made with LIKE has the key of the other."""
    text = "\n".join(converted_lines)
    findings = []
    for token in _TOKEN.finditer(text):
        if token.group("q") is None:
            continue
        body = _hide_strings(_SQL_COMMENT.sub(lambda c: _blank(c.group()), token.group("body")))
        for m in _TEMP_TABLE.finditer(body):
            rest = body[m.end():].split(";", 1)[0]
            if rest.strip() and not re.search(r"\bdistributed\b", rest, re.IGNORECASE) \
                    and not re.match(r"\s*\(\s*like\b", rest, re.IGNORECASE):
                findings.append(Finding(
                    _line_at(text, token.start("body") + m.start()),
                    "Temporary table without a distribution key", _one_line(m.group())))
    return findings
