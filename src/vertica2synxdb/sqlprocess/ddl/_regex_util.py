"""Shared regex helper for the DDL classes."""


def sub_first(pattern, repl, s):
    """Java String.replaceFirst with a LITERAL replacement.

    Uses a function replacement so backslashes and ``\\g``/``$`` sequences in
    ``repl`` are not interpreted as group references (the generated clauses
    contain parentheses and other regex-special text).
    """
    return pattern.sub(lambda _m: repl, s, count=1)
