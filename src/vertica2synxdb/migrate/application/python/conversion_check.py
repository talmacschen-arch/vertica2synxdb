"""Post-conversion check for the python job: what still needs a human.

Not in the Java tool. The job only converts SQL written as ``verticasql`` /
``verticasql_check`` with a ``'''`` string; anything else used to pass through
unchanged while the script was reported as PASS. This check lists

  * SQL strings in the source script that were not converted, and
  * Vertica-only syntax left in the converted script.

It is a fixed set of patterns and only reports: it never changes the output or the
job result. SQL assembled from fragments (``"... from " + table``) is recognised only
if a fragment starts like a statement.
"""

import re
from typing import List, NamedTuple, Sequence, Tuple

__all__ = ["Finding", "find_unconverted_sql", "find_vertica_leftovers"]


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
    r"|\b(?:getdate|ifnull|isnull|zeroifnull|nullifzero|datediff|timestampdiff|listagg"
    r"|strcat|strsplit|analyze_statistics|analyze_constraints|swap_partitions_between_tables"
    r"|move_partitions_to_table|copy_partitions_to_table|drop_partitions|copy_table"
    r"|purge_table|purge_partition|make_ahm_now)\s*\(",
    re.IGNORECASE)
_CONNECTION_LEFTOVERS = re.compile(
    r"\bvsql\s+-|\bdsn\s*=\s*vertica\w*", re.IGNORECASE)

# Outside string literals and comments.
_CODE_LEFTOVERS = re.compile(r"\bvertica_python\b|\bverticasql\b", re.IGNORECASE)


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

    def scan(pattern, where, base):
        for hit in pattern.finditer(where):
            findings.append(Finding(
                _line_at(text, base + hit.start()), "Vertica syntax left", _one_line(hit.group())))

    code = text
    for m in _TOKEN.finditer(text):
        code = code[:m.start()] + _blank(m.group()) + code[m.end():]
        if m.group("q") is not None:
            body = _SQL_COMMENT.sub(lambda c: _blank(c.group()), m.group("body"))
            scan(_SQL_LEFTOVERS, body, m.start("body"))
            scan(_CONNECTION_LEFTOVERS, m.group("body"), m.start("body"))
    scan(_CODE_LEFTOVERS, code, 0)
    return sorted(findings)
