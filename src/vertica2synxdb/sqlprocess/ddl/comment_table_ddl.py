"""CommentTableDDL, ported from migrate/schema/ddl/CommentTableDDL.java.

``COMMENT ON TABLE <schema.table> IS '...'`` — passthrough: ``convert()`` returns
the statement unchanged. (The Java class declared schema/table-name fields but
never populated them; omitted here until a consumer needs them.)

The V25 three-part name in the comment target is normalized to two-part upstream,
in do_native_conversion's namespace pre-pass — see the ddl package docstring.
"""

from .ddl_obj import DDLObj


class CommentTableDDL(DDLObj):
    def convert(self):
        return self.stmt
