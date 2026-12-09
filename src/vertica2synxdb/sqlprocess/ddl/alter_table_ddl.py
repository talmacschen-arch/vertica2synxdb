"""AlterTableDDL, ported from migrate/schema/ddl/AlterTableDDL.java.

Vertica EXPORT_OBJECTS can emit constraints as ``ALTER TABLE ... ADD CONSTRAINT
... PRIMARY KEY ...``. Such statements are dropped (Vertica PK/UNIQUE are not
enforced and the target does not want them here); any other ALTER TABLE passes
through unchanged.

Fidelity: matches the Java exactly — whitespace is collapsed with ``\\s+`` -> one
space, then a **case-sensitive** ``contains("PRIMARY KEY")`` (EXPORT_OBJECTS emits
upper-case ``PRIMARY KEY``).
"""

import re

from .ddl_obj import DDLObj

_WS = re.compile(r"\s+")


class AlterTableDDL(DDLObj):
    def convert(self):
        if "PRIMARY KEY" in _WS.sub(" ", self.stmt):
            return ""
        return self.stmt
