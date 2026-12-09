"""KSafeDDL, ported from migrate/schema/ddl/KSafeDDL.java.

``SELECT MARK_DESIGN_KSAFE(n);`` is Vertica-only and dropped on the target:
``convert()`` returns ``""``.
"""

from .ddl_obj import DDLObj


class KSafeDDL(DDLObj):
    def convert(self):
        return ""
