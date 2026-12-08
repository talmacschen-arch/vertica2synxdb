"""Validation helpers, ported from com.hashdata.vt2hd.utility.CheckUtility."""

__all__ = ["check_null_empty", "check_numeric", "is_numeric"]


def check_null_empty(v_name: str, input_value, context: str) -> None:
    """Raise ValueError if ``input_value`` is None or empty."""
    if input_value is None or input_value == "":
        raise ValueError(
            "%s [%s] is null or empty string, which is not expected, context [%s]\n"
            % (v_name, input_value, context)
        )


def check_numeric(v_name: str, input_value, context: str) -> None:
    """Raise ValueError if ``input_value`` is not all ASCII digits."""
    if not is_numeric(input_value):
        raise ValueError(
            "%s [%s] is null or not a numeric value, which is not expected, context [%s]\n"
            % (v_name, input_value, context)
        )


def is_numeric(s) -> bool:
    """True iff ``s`` is non-empty and every character is an ASCII digit 0-9.

    Uses an explicit ASCII check (not str.isdigit, which accepts some non-ASCII
    digit characters) to match Java's intent for numeric strings like ports.
    """
    if s is None or len(s) == 0:
        return False
    for ch in s:
        if ch not in "0123456789":
            return False
    return True
