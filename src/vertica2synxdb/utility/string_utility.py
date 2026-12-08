"""String helpers, ported from com.hashdata.vt2hd.utility.StringUtility.

Table-name helpers treat a name as ``schema.table`` (or bare ``table``), and
operate over comma-separated lists where the Java original did.
"""

import re
from typing import Optional

__all__ = [
    "remove_schema_name",
    "get_schema_name",
    "get_table_name",
    "compose_table_name",
    "is_not_empty_string",
    "is_empty_string",
    "remove_dup_items_in_str",
]


def remove_schema_name(names: str) -> str:
    """For each comma-separated name, drop everything up to and incl. the last dot.

    ``"aa.bb,cc"`` -> ``"bb,cc"``. Mirrors Java ``replaceFirst(".*\\.", "")``
    (greedy, so it strips through the *last* dot) applied per item, re-joined
    with ``,``.
    """
    name_array = names.split(",")
    result = []
    for name in name_array:
        if "." in name:
            result.append(re.sub(r".*\.", "", name, count=1))
        else:
            result.append(name)
    return ",".join(result)


def get_schema_name(full_name: str) -> str:
    """Return the schema part of ``schema.table`` or ``""`` if none.

    Mirrors Java ``replaceFirst("\\..*", "")`` (strips from the *first* dot).
    """
    if "." in full_name:
        return re.sub(r"\..*", "", full_name, count=1)
    return ""


def get_table_name(full_name: str) -> str:
    """Return the table part of ``schema.table`` (bare name passes through)."""
    return remove_schema_name(full_name)


def compose_table_name(schema_name: Optional[str], table_name: str) -> str:
    """``schema.table`` when schema is non-empty, else bare ``table``."""
    if is_not_empty_string(schema_name):
        return "%s.%s" % (schema_name, table_name)
    return table_name


def is_not_empty_string(s: Optional[str]) -> bool:
    return s is not None and s != ""


def is_empty_string(s: Optional[str]) -> bool:
    return s is None or s == ""


def remove_dup_items_in_str(s: str) -> str:
    """Split on ``,``, trim each item, drop later duplicates, re-join with ``, ``.

    Order-preserving de-duplication (first occurrence wins).
    """
    items = s.split(",")
    uniq = []
    for item in items:
        trimmed = item.strip()
        if trimmed not in uniq:
            uniq.append(trimmed)
    return ", ".join(uniq)
