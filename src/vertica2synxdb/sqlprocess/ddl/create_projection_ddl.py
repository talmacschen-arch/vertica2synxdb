"""CreateProjectionDDL, ported from migrate/schema/ddl/CreateProjectionDDL.java.

A Vertica projection is **dropped** on the target (``convert()`` returns ``""``),
but before being dropped it is the **only source of the distribution key**: its
``SEGMENTED BY hash(cols)`` is extracted here and injected into the matching
CreateTableDDL's ``DISTRIBUTED BY`` by do_native_conversion's second round.

Parse (all case-insensitive, mirroring the Java):
  - ``SEGMENTED BY hash((.+?))`` -> ``segmented_by``: de-duplicate columns
    (Vertica allows dup cols in a projection) then strip ``table.`` prefixes
    (3x/Greenplum disallow ``table.col`` in DISTRIBUTED BY). An UNSEGMENTED
    projection has no match -> ``segmented_by`` stays None.
  - ``CREATE PROJECTION ([\\w.]+)`` -> ``schema_projection_name`` (the ``[\\w.]+``
    class stops before the ``/*+basename(...)*/`` hint and whitespace).
  - ``FROM (.+)`` -> ``schema_table_name`` (the base table the projection is on).

Namespace note: the V25 three-part names must already be reduced to two-part by
do_native_conversion's namespace pre-pass before parse runs here.
"""

import re

from .ddl_obj import DDLObj
from ...utility import string_utility

_SEGMENTED_BY = re.compile(r"SEGMENTED\s+BY\s+hash\((.+?)\)", re.IGNORECASE)
_PROJECTION_NAME = re.compile(r"CREATE\s+PROJECTION\s+([\w.]+)\s*", re.IGNORECASE)
_FROM = re.compile(r"FROM (.+)", re.IGNORECASE)


class CreateProjectionDDL(DDLObj):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.schema_projection_name = None
        self.schema_table_name = None
        self.segmented_by = None
        self.k_safe = 0

    def parse(self, stmt):
        super().parse(stmt)

        m = _SEGMENTED_BY.search(stmt)
        if m:
            segmented_by = m.group(1)
            # Vertica allows duplicate column names in a projection; de-dup first.
            segmented_by = string_utility.remove_dup_items_in_str(segmented_by)
            # 3x/Greenplum disallow table.col in DISTRIBUTED BY -> keep col only.
            self.segmented_by = string_utility.remove_schema_name(segmented_by)

        m = _PROJECTION_NAME.search(stmt)
        if m:
            self.schema_projection_name = m.group(1)

        m = _FROM.search(stmt)
        if m:
            self.schema_table_name = m.group(1)

    def convert(self):
        return ""
