"""Date helpers, ported from com.hashdata.vt2hd.utility.DateUtility.

Expands a stat-column value spec (as given on the command line) into the
concrete list of day / month / year partition values it denotes.

Supported item forms (comma-separated):
  - a single value: ``20231017`` / ``202310`` / ``2023``
  - an inclusive range ``begin-end`` of equal-length endpoints, iterated by
    day (len 8), month (len 6) or year (len 4).
"""

from datetime import date, timedelta
from typing import List

__all__ = ["validate_stat_column_value", "flatten_input_date_string"]


def validate_stat_column_value(stat_column: str, stat_column_value_items_flatten: List[str]) -> None:
    """Raise ValueError if a flattened value length is wrong for its stat column.

    statis_date -> 8 chars, statis_month -> 6, statis_year -> 4. Other columns
    (or empty) are not checked. Mirrors the Java IllegalArgumentException paths.
    """
    if not stat_column:
        return
    sc = stat_column.lower()
    if sc not in ("statis_date", "statis_month", "statis_year"):
        return
    for v in stat_column_value_items_flatten:
        if sc == "statis_date" and len(v) != 8:
            raise ValueError(
                "invalid stat-column-value, parameter [%s], value [%s]" % (stat_column, v)
            )
        if sc == "statis_month" and len(v) != 6:
            raise ValueError(
                "invalid stat-column-value, parameter [%s], value [%s]" % (stat_column, v)
            )
        if sc == "statis_year" and len(v) != 4:
            raise ValueError(
                "invalid stat-column-value, parameter [%s], value [%s]" % (stat_column, v)
            )


def _iter_days(begin: str, end: str) -> List[str]:
    d0 = date(int(begin[0:4]), int(begin[4:6]), int(begin[6:8]))
    d1 = date(int(end[0:4]), int(end[4:6]), int(end[6:8]))
    out = []
    cur = d0
    while cur <= d1:
        out.append(cur.strftime("%Y%m%d"))
        cur += timedelta(days=1)
    return out


def _iter_months(begin: str, end: str) -> List[str]:
    y, m = int(begin[0:4]), int(begin[4:6])
    y1, m1 = int(end[0:4]), int(end[4:6])
    out = []
    while (y, m) <= (y1, m1):
        out.append("%04d%02d" % (y, m))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return out


def _iter_years(begin: str, end: str) -> List[str]:
    y, y1 = int(begin), int(end)
    return ["%04d" % yy for yy in range(y, y1 + 1)]


def flatten_input_date_string(stat_column_value: str) -> List[str]:
    """Expand a stat-column value spec into its concrete list of values.

    ``None`` -> ``[]``. A plain item passes through; a ``begin-end`` item is
    expanded inclusively. Endpoints are swapped if out of order (lexicographic,
    matching the Java ``compareTo`` behaviour for equal-length numeric strings).
    """
    result: List[str] = []
    if stat_column_value is None:
        return result

    for item in stat_column_value.split(","):
        if "-" in item:
            pair = item.split("-")
            if len(pair) != 2:
                raise ValueError(
                    "invalid stat-column=-value parameter value: [%s], [%s] has more than one '-' "
                    % (stat_column_value, item)
                )
            begin, end = pair[0], pair[1]
            if len(begin) != len(end):
                raise ValueError(
                    "invalid stat-column=-value parameter value: [%s], [%s] range two ends have diff length"
                    % (stat_column_value, item)
                )
            if begin > end:
                begin, end = end, begin

            n = len(begin)
            if n == 8:
                result.extend(_iter_days(begin, end))
            elif n == 6:
                result.extend(_iter_months(begin, end))
            elif n == 4:
                result.extend(_iter_years(begin, end))
            else:
                raise ValueError(
                    "invalid stat-column=-value parameter value: [%s], [%s] only support date/month/year value"
                    % (stat_column_value, item)
                )
        else:
            result.append(item)

    return result
