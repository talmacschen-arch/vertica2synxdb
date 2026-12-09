"""RawDDL, ported from migrate/schema/ddl/RawDDL.java.

Catch-all for comment lines (``--``) and any statement do_parse does not
recognize. Passthrough: ``convert()`` returns the statement verbatim (identical
to the base, kept as its own class to mirror the Java dispatch targets).
"""

from .ddl_obj import DDLObj


class RawDDL(DDLObj):
    def convert(self):
        return self.stmt
