"""CreateFunctionDDL, ported from migrate/schema/ddl/CreateFunctionDDL.java.

Vertica ``CREATE FUNCTION`` is dropped on the target (function migration is out of
scope for M6): ``convert()`` returns ``""``.
"""

from .ddl_obj import DDLObj


class CreateFunctionDDL(DDLObj):
    def convert(self):
        return ""
