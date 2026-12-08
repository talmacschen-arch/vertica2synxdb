"""Data comparison helpers, ported from com.hashdata.vt2hd.utility.DataUtility.

``compare_value`` compares two comma-separated value rows (source vs target)
with a configurable decimal ``scale`` tolerance: integer parts must match
exactly; fractional parts must match up to ``scale`` digits, and any extra
fractional digits beyond the common prefix must be all zeros.
"""

from decimal import Decimal, ROUND_HALF_UP

from . import log_utility

__all__ = ["calculate_percentage_str", "compare_value"]


def calculate_percentage_str(v1: int, v2: int) -> str:
    """``v1/v2`` as a width-3, 0-decimal percentage string, e.g. ``" 50%"``.

    Mirrors Java ``String.format("%3.0f%%", (v1*1.0/v2*1.0)*100)``. Java's
    Formatter rounds HALF_UP, which Python's ``%f`` does not, so rounding is
    done explicitly.
    """
    val = (v1 * 1.0) / (v2 * 1.0) * 100.0
    rounded = Decimal(repr(val)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return "%3d%%" % int(rounded)


def _print_compare_error(i, value1, v1, value2, v2):
    log_utility.print_run_info_f(
        "NOT Same, position [%d], value1 [%s] is [%s] , value2 [%s] is [%s].\n",
        i, value1, v1, value2, v2,
    )
    log_utility.print_run_info_f(
        "比较结果不一致, 位置 [%d], "
        "源端值 [%s] 中是 [%s] , "
        "目标端值 [%s] 中是 [%s].\n",
        i, value1, v1, value2, v2,
    )


def compare_value(value1: str, value2: str, scale: int) -> bool:
    """Compare two comma-separated value rows within ``scale`` decimal digits.

    Returns True when considered equal. Direct port of DataUtility.compareValue:
      - different field count -> not equal
      - one side has a dot and the other does not -> not equal
      - neither has a dot -> case-insensitive string equality
      - both have dots -> integer parts must be equal; fractional parts compared
        truncated to ``scale`` digits, and the longer side's extra digits (beyond
        the common prefix) must be all zeros.
    """
    value1_array = value1.split(",")
    value2_array = value2.split(",")
    if len(value1_array) != len(value2_array):
        log_utility.print_run_info_f(
            "NOT Same, value1 [%s] has [%d] subpart, value2 [%s] has [%d] subpart.\n",
            value1, len(value1_array), value2, len(value2_array),
        )
        return False

    for i in range(len(value1_array)):
        v1 = value1_array[i]
        v2 = value2_array[i]

        has_dot_1 = "." in v1
        has_dot_2 = "." in v2

        if has_dot_1 != has_dot_2:
            _print_compare_error(i, value1, v1, value2, v2)
            return False

        if not has_dot_1 and not has_dot_2:
            if v1.lower() != v2.lower():
                _print_compare_error(i, value1, v1, value2, v2)
                return False
            continue

        # both have '.'
        v1_array = v1.split(".")
        v2_array = v2.split(".")

        if len(v1_array) > 2 or len(v2_array) > 2:
            _print_compare_error(i, value1, v1, value2, v2)
            return False

        if v1_array[0].lower() != v2_array[0].lower():
            _print_compare_error(i, value1, v1, value2, v2)
            return False

        dot_number_1 = v1_array[1][: min(len(v1_array[1]), scale)]
        dot_number_2 = v2_array[1][: min(len(v2_array[1]), scale)]

        common_len = min(len(dot_number_1), len(dot_number_2))
        if dot_number_1[:common_len].lower() != dot_number_2[:common_len].lower():
            _print_compare_error(i, value1, v1, value2, v2)
            return False

        extra_part = ""
        if len(dot_number_1) > len(dot_number_2):
            extra_part = dot_number_1[common_len:]
        elif len(dot_number_2) > len(dot_number_1):
            extra_part = dot_number_2[common_len:]

        for ch in extra_part:
            if ch != "0":
                _print_compare_error(i, value1, v1, value2, v2)
                return False

    return True
