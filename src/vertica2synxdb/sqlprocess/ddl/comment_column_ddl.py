"""CommentColumnDDL, ported from migrate/schema/ddl/CommentColumnDDL.java.

``COMMENT ON COLUMN <schema>.<table_or_projection>.<col> IS '...'``.

Vertica's EXPORT_OBJECTS attaches column comments to a **projection** name (with a
``_super``/``_b0``/``_v1`` suffix), not the real table. do_native_conversion's
second round decides the real table name and sets it here (``adjust_schema_table_name``
when a matching projection is found, or ``table_name`` rewritten to the de-suffixed
name); ``convert()`` then rewrites the statement's name accordingly and lowercases
the column name.

Parse regex (case-insensitive): ``COMMENT ON COLUMN (.+?).(.+?).(.+?) (.+?)`` ->
schema / table / column. NOTE this assumes a **two-part** ``schema.table.col``; the
V25 three-part name must be reduced upstream (namespace pre-pass) or the groups
shift. Column name keeps its surrounding quotes.

Decision (M6, ported deliberately differently from Java): the Java original had a
one-off hard-coded exception for a specific customer table/column
(``csapdw.tb_dw_mk_crso_outbound_business_info_day`` / ``"NUMBER"``) that skipped
lowercasing. That hack is **removed** here — column names are always lowercased.
"""

import re

from .ddl_obj import DDLObj

_COMMENT_ON_COLUMN = re.compile(
    r"COMMENT\s+ON\s+COLUMN\s+(.+?)\.(.+?)\.(.+?) (.+?)", re.IGNORECASE
)


class CommentColumnDDL(DDLObj):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.schema_name = None
        self.table_name = None
        self.origin_table_name = None
        self.col_name = None
        self._schema_table_name_new = None

    def parse(self, stmt):
        super().parse(stmt)
        m = _COMMENT_ON_COLUMN.search(stmt)
        if m:
            self.schema_name = m.group(1)
            self.table_name = m.group(2)
            self.origin_table_name = self.table_name
            self.col_name = m.group(3)

    def get_schema_table_name(self):
        if self._schema_table_name_new is not None:
            return self._schema_table_name_new
        return "%s.%s" % (self.schema_name, self.table_name)

    def adjust_schema_table_name(self, schema_table_name_new):
        self._schema_table_name_new = schema_table_name_new

    def convert(self):
        origin = self.stmt
        if self._schema_table_name_new:
            converted = origin.replace(
                "%s.%s" % (self.schema_name, self.origin_table_name),
                self._schema_table_name_new,
            )
        elif self.origin_table_name.lower() != self.table_name.lower():
            converted = origin.replace(
                "%s.%s" % (self.schema_name, self.origin_table_name),
                "%s.%s" % (self.schema_name, self.table_name),
            )
        else:
            converted = origin

        # Lowercase the column name (customer-specific hard-coded skip removed).
        converted = converted.replace(self.col_name, self.col_name.lower())
        return converted
