r"""Java-regex compatibility layer.

The original tool drives SQL rewriting with ~135 regex rules authored against
``java.util.regex`` and ``String.replaceAll`` / ``replaceFirst``. Java and
Python differ in two places that matter here:

1. **Replacement group references.** Java uses ``$1`` (and ``${name}``) in the
   replacement string, with ``\`` as the escape character. Python ``re`` uses
   ``\1`` / ``\g<1>`` / ``\g<name>`` and treats ``$`` literally.

2. **Whole-string match.** Java ``String.matches(regex)`` anchors the whole
   input; the Python equivalent is ``re.fullmatch``, not ``re.match``.

The *pattern* syntax used by the rules (``\s \w \d [\s\S] (?i) \.`` grouping,
alternation, anchors) is compatible between the two engines, so patterns are
passed through unchanged. Only the replacement string and the match semantics
are translated here.

Centralising this means no other module hand-translates ``$1`` -> ``\1``.
Ported from the implicit contract exercised by DataUtilityTest (test_regex_*).
"""

import re

__all__ = [
    "convert_replacement",
    "replace_all",
    "replace_first",
    "matches",
    "find",
]


def convert_replacement(java_replacement: str) -> str:
    r"""Translate a Java ``replaceAll`` replacement string to a Python one.

    Java rules:
      - ``$n`` / ``$nn``  -> group n
      - ``${name}``       -> named group
      - ``\x``            -> literal x (``\`` escapes the next char)
    Python output uses the unambiguous ``\g<n>`` / ``\g<name>`` form so that a
    group reference immediately followed by a literal digit (e.g. Java ``$1`` +
    ``0``) does not merge into ``\10``.
    """
    out = []
    i = 0
    n = len(java_replacement)
    while i < n:
        c = java_replacement[i]
        if c == "\\":
            # Java escape: the next char is literal.
            i += 1
            if i < n:
                nxt = java_replacement[i]
                if nxt == "\\":
                    out.append("\\\\")
                else:
                    # '$' and any other char become literal in Python's repl.
                    out.append(nxt)
                i += 1
            else:
                # trailing backslash -> literal backslash
                out.append("\\\\")
        elif c == "$":
            i += 1
            if i < n and java_replacement[i] == "{":
                # ${name}
                j = java_replacement.find("}", i)
                if j == -1:
                    # malformed; treat '$' as literal
                    out.append("$")
                else:
                    name = java_replacement[i + 1 : j]
                    out.append("\\g<%s>" % name)
                    i = j + 1
            elif i < n and java_replacement[i].isdigit():
                # $n or $nn ... Java is greedy over digits for the group number.
                j = i
                while j < n and java_replacement[j].isdigit():
                    j += 1
                num = java_replacement[i:j]
                out.append("\\g<%s>" % num)
                i = j
            else:
                # lone '$' (Java would error; be lenient -> literal)
                out.append("$")
        else:
            out.append(c)
            i += 1
    return "".join(out)


# Global (non-scoped, non-negating) inline flag group, e.g. ``(?i)`` or ``(?is)``.
# Java allows it anywhere in the pattern; Python only tolerates it at position 0
# and *raises* (``re.error``) from 3.11 on when it appears elsewhere. The config
# rules (notably the python-element ``DSN-name`` patterns such as ``'(?i)Vertica'``)
# put it mid-pattern, so we lift any such group out and fold it into the ``flags``
# argument, which is position-independent and equivalent for these rules.
_INLINE_GLOBAL_FLAG_RE = re.compile(r"\(\?([aiLmsux]+)\)")
_FLAG_LETTER = {
    "a": re.A, "i": re.I, "L": re.L, "m": re.M, "s": re.S, "u": re.U, "x": re.X,
}


def _hoist_inline_global_flags(java_pattern: str, flags: int):
    """Return ``(pattern, flags)`` with every global inline flag group removed from
    the pattern and OR-ed into ``flags``. Patterns without such a group (and ones
    where it is already at the start) come back semantically unchanged.
    """
    if "(?" not in java_pattern:
        return java_pattern, flags

    extra = 0

    def _collect(m):
        nonlocal extra
        for letter in m.group(1):
            extra |= _FLAG_LETTER[letter]
        return ""

    new_pattern = _INLINE_GLOBAL_FLAG_RE.sub(_collect, java_pattern)
    return new_pattern, flags | extra


def replace_all(text: str, java_pattern: str, java_replacement: str, flags: int = 0) -> str:
    """Equivalent of Java ``text.replaceAll(java_pattern, java_replacement)``."""
    repl = convert_replacement(java_replacement)
    pattern, flags = _hoist_inline_global_flags(java_pattern, flags)
    return re.sub(pattern, repl, text, count=0, flags=flags)


def replace_first(text: str, java_pattern: str, java_replacement: str, flags: int = 0) -> str:
    """Equivalent of Java ``text.replaceFirst(java_pattern, java_replacement)``."""
    repl = convert_replacement(java_replacement)
    pattern, flags = _hoist_inline_global_flags(java_pattern, flags)
    return re.sub(pattern, repl, text, count=1, flags=flags)


def matches(text: str, java_pattern: str, flags: int = 0) -> bool:
    """Equivalent of Java ``text.matches(java_pattern)`` (whole-string anchor)."""
    pattern, flags = _hoist_inline_global_flags(java_pattern, flags)
    return re.fullmatch(pattern, text, flags=flags) is not None


def find(text: str, java_pattern: str, flags: int = 0) -> bool:
    """Equivalent of Java ``Matcher.find()``: is the pattern present anywhere?"""
    pattern, flags = _hoist_inline_global_flags(java_pattern, flags)
    return re.search(pattern, text, flags=flags) is not None
