"""CreateTemporaryTableDDL, ported from migrate/schema/ddl/CreateTemporaryTableDDL.java.

``CREATE LOCAL TEMPORARY TABLE ... ON COMMIT PRESERVE ROWS ORDER BY ... SEGMENTED BY
hash(col) ALL NODES``. Simpler than CreateTableDDL: it carries its own SEGMENTED BY
(no projection round-2 injection needed). convert():
  - drop ORDER BY (first the ``ORDER BY ... SEGMENTED BY`` form keeping SEGMENTED BY,
    then any remaining ORDER BY ...)
  - SEGMENTED BY hash(cols) ALL NODES -> ctx.v4x ? DISTRIBUTED RANDOMLY : DISTRIBUTED
    BY (cols)
  - compression/tablespace: if ON COMMIT PRESERVE ROWS, compression goes *before* it
    and tablespace *after* it (temp-table ordering differs from normal tables);
    else positioned before DISTRIBUTED BY / PARTITION BY, else appended
  - AS SELECT special case, skipped when ON COMMIT already placed the clauses (Java
    added them a second time, which the target rejects); then datatype mapping (M5)
  - NB: unlike CreateTableDDL, the result is NOT terminated with ';'.
"""

import re

from .ddl_obj import DDLObj
from ._regex_util import sub_first
from ...utility import string_utility
from ..converter import do_datatype_conversion, do_datatype_conversion_v2

_SEGMENTED_BY = re.compile(r"SEGMENTED\s+BY\s+hash\s*\(([^)]+)\)", re.IGNORECASE)
_NAME = re.compile(r"CREATE\s+local\s+temporary\s+TABLE\s+([\w.]+)\s*", re.IGNORECASE)
_ORDER_BY_TO_SEGMENTED = re.compile(
    r"ORDER\s+BY\s+[\w.,\s]+SEGMENTED\s+BY", re.IGNORECASE)
_ORDER_BY = re.compile(r"ORDER\s+BY\s+[\w.,\s]+", re.IGNORECASE)
_SEGMENTED_ALL_NODES = re.compile(
    r"SEGMENTED BY\s+hash\s*\(([^)]+)\)\s+ALL\s+NODES", re.IGNORECASE)
_ON_COMMIT = re.compile(r"ON\s+COMMIT\s+PRESERVE\s+ROWS", re.IGNORECASE)
_DISTRIBUTED_BY = re.compile(r"DISTRIBUTED\s+BY", re.IGNORECASE)
_PARTITION_BY = re.compile(r"PARTITION\s+BY", re.IGNORECASE)
_AS_SELECT = re.compile(r"\bas\s+select\b", re.IGNORECASE)  # Java: lower case only


class CreateTemporaryTableDDL(DDLObj):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.schema_table_name = None
        self.schema_name = None
        self.table_name = None
        self.partition_by = None
        self.segmented_by = None

    def parse(self, stmt):
        super().parse(stmt)
        m = _SEGMENTED_BY.search(stmt)
        if m:
            self.segmented_by = string_utility.remove_schema_name(m.group(1))
        m = _NAME.search(stmt)
        if m:
            self.schema_table_name = m.group(1)
        # Java records the raw stmt here (CreateTemporaryTableDDL.java:93), used by
        # doFunctionConversion's check-column-datatype cast rewrite. Needed by M9b.
        self.ctx.add_one_create_table_stmt(stmt)

    def convert(self):
        ctx = self.ctx
        converted = self.stmt

        converted = sub_first(_ORDER_BY_TO_SEGMENTED, "SEGMENTED BY", converted)
        converted = sub_first(_ORDER_BY, "", converted)

        if self.segmented_by is not None:
            if ctx.v4x:
                converted = sub_first(_SEGMENTED_ALL_NODES, "DISTRIBUTED RANDOMLY", converted)
            else:
                converted = sub_first(
                    _SEGMENTED_ALL_NODES, "DISTRIBUTED BY (" + self.segmented_by + ")", converted)

        cc = ctx.get_compression_clause() or ""
        ts = ctx.get_tablespace_clause() or ""
        comp_ts = cc + ts

        if _ON_COMMIT.search(converted):
            # temp-table ordering: compression before ON COMMIT, tablespace after
            converted = sub_first(
                _ON_COMMIT, cc + "\n" + "ON COMMIT PRESERVE ROWS" + "\n" + ts, converted)
        elif _DISTRIBUTED_BY.search(converted):
            converted = sub_first(_DISTRIBUTED_BY, comp_ts + "\n" + "DISTRIBUTED BY", converted)
        elif _PARTITION_BY.search(converted):
            converted = sub_first(_PARTITION_BY, comp_ts + "\n" + "PARTITION BY", converted)
        else:
            converted += "\n" + comp_ts

        # With ON COMMIT the clauses are already in place, ahead of AS SELECT.
        if _AS_SELECT.search(converted) and not _ON_COMMIT.search(converted):
            if comp_ts:
                converted = converted.replace(comp_ts, "")
            converted = sub_first(_AS_SELECT, " %s as select " % comp_ts, converted)

        datatype_result = do_datatype_conversion([converted], ctx)
        datatype_v2_result = do_datatype_conversion_v2(datatype_result, ctx)
        return "\n".join(datatype_v2_result)
