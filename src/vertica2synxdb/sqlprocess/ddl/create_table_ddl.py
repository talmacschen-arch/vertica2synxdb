"""CreateTableDDL, ported from migrate/schema/ddl/CreateTableDDL.java.

The core of M6: turns a Vertica CREATE TABLE (from EXPORT_OBJECTS) into a SynxDB/
Cloudberry CREATE TABLE. Pure string/regex rewriting (not AST). convert() order:
  1. trim + drop ';' + drop EXCLUDE SCHEMA PRIVILEGES
  2. drop inline PK/UNIQUE constraints  [M6 decision 2 — see below]
  3. distribution-column override (ctx.table_distribution_column)
  4. partition-column override (ctx.table_partition_column / NO_PARTITION_COLUMN /
     ignore-specify behavior); REPLICATED forces no partition
  5. partition clause: generate_partition_clause (config-driven PARTITION BY LIST)
     replaces the source PARTITION BY, else the source clause is dropped
  6. distribution clause: DISTRIBUTED REPLICATED / RANDOMLY / BY (cols); for the
     plain case, ctx.v4x -> RANDOMLY else DISTRIBUTED BY (cols)  [decision 1:
     SynxDB 4.5 is not v4x (version has no "Enterprise") so it keeps DISTRIBUTED BY]
  7. drop-before-create: DROP TABLE IF EXISTS / ALTER TABLE ... RENAME TO prefix
  8. CREATE SCHEMA IF NOT EXISTS prefix (schema-mapped)
  9. compression + tablespace clause (positioned before DISTRIBUTED/PARTITION)
  10. AS SELECT special case
  11. datatype mapping (M5 do_datatype_conversion / _v2)

segmented_by (the distribution key) comes from the CREATE TABLE's own SEGMENTED BY
hash(...), as scripts write it (not in Java). EXPORT_OBJECTS puts it on the projection
instead; do_native_conversion's second round then injects it from there. partition_by IS parsed here from PARTITION BY (expr).

M6 decision 2 (deliberately different from Java): the Java original left inline
"CONSTRAINT c PRIMARY KEY (col) DISABLED" untouched, which fails on the target
("syntax error at or near DISABLED"). Here such inline PRIMARY KEY / UNIQUE
constraints are dropped entirely — consistent with AlterTableDDL dropping PK
constraints — so the DISABLED/ENABLED keyword never reaches the target.
"""

import re

from .ddl_obj import DDLObj
from ._regex_util import move_before_as_query, remove_segmentation, sub_first
from ...utility import string_utility, check_utility, log_utility
from ..converter import (
    do_datatype_conversion,
    do_datatype_conversion_v2,
    do_schema_map_conversion_one_stmt,
)

_PARTITION_BY_EXPR = re.compile(r"PARTITION\s+BY\s+\((.+?)\)", re.IGNORECASE)
# PARTITION BY col, without parentheses, at the end of the statement
_PARTITION_BY_BARE = re.compile(r"(PARTITION\s+BY)\s+([\w.]+)(?=\s*(?:;|\Z))", re.IGNORECASE)
_CREATE_TABLE_NAME = re.compile(r"CREATE\s+TABLE\s+([\w.]+)\s*", re.IGNORECASE)
_EXCLUDE_PRIV = re.compile(r"EXCLUDE\s+SCHEMA\s+PRIVILEGES", re.IGNORECASE)
# Inline PK/UNIQUE constraint incl. the leading comma and trailing DISABLED/ENABLED.
_INLINE_CONSTRAINT = re.compile(
    r",\s*CONSTRAINT\s+\w+\s+(?:PRIMARY\s+KEY|UNIQUE)\s*\([^)]*\)"
    r"(?:\s+(?:DISABLED|ENABLED))?",
    re.IGNORECASE,
)
_PARTITION_BY_CLAUSE = re.compile(r"PARTITION\s+BY\s+\(.+?\)+", re.IGNORECASE)
_PARTITION_BY = re.compile(r"PARTITION\s+BY", re.IGNORECASE)
_DISTRIBUTED_BY = re.compile(r"DISTRIBUTED\s+BY", re.IGNORECASE)
_DISTRIBUTED_REPLICATED = re.compile(r"DISTRIBUTED\s+REPLICATED", re.IGNORECASE)
_DISTRIBUTED_RANDOMLY = re.compile(r"DISTRIBUTED\s+RANDOMLY", re.IGNORECASE)
_NAME = r"(?:[\w.\"$]|%\(\w+\)s)+"
_LIKE = re.compile(
    r"(CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?" + _NAME + r"\s+)LIKE\s+(" + _NAME + r")"
    r"(?:\s+(?:INCLUDING|EXCLUDING)\s+PROJECTIONS)?\s*\Z", re.IGNORECASE)


class CreateTableDDL(DDLObj):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.schema_table_name = None
        self.schema_name = None
        self.table_name = None
        self.partition_by = None
        self.segmented_by = None

    def parse(self, stmt):
        original = stmt
        stmt, key = remove_segmentation(stmt)
        if key is not None:
            self.segmented_by = string_utility.remove_schema_name(key)
        stmt = _PARTITION_BY_BARE.sub(r"\1 (\2)", stmt)
        super().parse(stmt)

        m = _PARTITION_BY_EXPR.search(stmt)
        if m:
            self.partition_by = string_utility.remove_schema_name(m.group(1))

        m = _CREATE_TABLE_NAME.search(stmt)
        if m:
            self.schema_table_name = m.group(1)
        else:
            raise ValueError(
                "Invalid create table statement, table name not found, stmt [%s]" % stmt)
        # Java records the raw create-table stmt here (CreateTableDDL.java:102);
        # SQLConverter.doFunctionConversion's check-column-datatype path
        # (_find_and_process_way2) looks up a column's declared type in these to
        # decide casts like `0::bigint` vs `0::varchar`. Needed by the python job.
        self.ctx.add_one_create_table_stmt(original)

    def convert(self):
        ctx = self.ctx
        origin_stmt = self.stmt

        converted = origin_stmt.strip().replace(";", "")
        converted = sub_first(_EXCLUDE_PRIV, "", converted)

        # M6 decision 2: drop inline PK/UNIQUE constraints (and their DISABLED).
        converted = _INLINE_CONSTRAINT.sub("", converted)

        # Not in Java. NOT NULL and the distribution are always copied, the rest on request.
        converted, is_like = _LIKE.subn(
            r"\1(like \2 including defaults including storage)", converted)

        segmented_by = self.segmented_by

        table_distribution_column = ctx.table_distribution_column
        if string_utility.is_not_empty_string(table_distribution_column):
            segmented_by = table_distribution_column

        # partition-column override
        table_partition_column = ctx.table_partition_column
        new_partition_by = self.partition_by
        if string_utility.is_not_empty_string(table_partition_column):
            if table_partition_column.upper() == "NO_PARTITION_COLUMN":
                new_partition_by = None
            elif ctx.behavior_option_table_create_ignore_specify_part_col:
                pass  # keep source partition column
            else:
                new_partition_by = table_partition_column

        # REPLICATED cannot coexist with a partition clause
        if segmented_by is not None and segmented_by.upper() == "DISTRIBUTED_REPLICATED":
            new_partition_by = None

        partition_by = new_partition_by

        # partition clause
        if partition_by is not None:
            partition_clause = self._generate_partition_clause(
                self.schema_table_name, partition_by)
            if not partition_clause:
                log_utility.print_run_info_f(
                    "Table partition conversion failed, table [%s], original "
                    "partition column [%s], original stmt [%s]\n",
                    self.schema_table_name, partition_by, origin_stmt)
            else:
                converted_new = sub_first(_PARTITION_BY_CLAUSE, partition_clause, converted)
                if converted_new == converted:
                    # source had no partition; append if the user asked for one
                    if string_utility.is_not_empty_string(table_partition_column):
                        converted_new = converted + "\n" + partition_clause
                converted = converted_new
        else:
            converted = sub_first(_PARTITION_BY_CLAUSE, "", converted)

        # distribution clause
        if segmented_by is not None:
            upper = segmented_by.upper()
            if upper == "DISTRIBUTED_REPLICATED":
                dist_clause = " DISTRIBUTED REPLICATED "
            elif upper == "DISTRIBUTED_RANDOMLY":
                dist_clause = " DISTRIBUTED RANDOMLY "
            else:
                if ctx.v4x:
                    dist_clause = " DISTRIBUTED RANDOMLY "
                else:
                    dist_clause = " DISTRIBUTED BY (" + segmented_by + ")"

            if string_utility.is_not_empty_string(partition_by):
                converted = sub_first(
                    _PARTITION_BY, dist_clause + "\n" + "PARTITION BY", converted)
            else:
                converted += dist_clause

        # drop-before-create
        drop_before_create = ctx.drop_before_create or ""
        if drop_before_create.lower() == "true":
            converted = ("DROP TABLE IF EXISTS %s ; \n" % self.schema_table_name) + converted
        elif drop_before_create.lower() == "rename":
            converted = self._rename_prefix() + converted

        # create schema if not exist
        if ctx.create_schema_if_not_exist:
            schema_name = string_utility.get_schema_name(self.schema_table_name)
            schema_name_new = do_schema_map_conversion_one_stmt(
                schema_name + ".", ctx).replace(".", "")
            if string_utility.is_not_empty_string(schema_name):
                converted = ("CREATE SCHEMA IF NOT EXISTS %s ; \n" % schema_name_new) + converted

        # compression + tablespace clause (before DISTRIBUTED / PARTITION)
        # LIKE takes the storage options of the other table.
        comp_ts = ("" if is_like else ctx.get_compression_clause() or "") + (ctx.get_tablespace_clause() or "")
        if string_utility.is_not_empty_string(comp_ts):
            if _DISTRIBUTED_BY.search(converted):
                converted = sub_first(_DISTRIBUTED_BY, comp_ts + "\n" + "DISTRIBUTED BY", converted)
            elif _DISTRIBUTED_REPLICATED.search(converted):
                converted = sub_first(_DISTRIBUTED_REPLICATED, comp_ts + "\n" + "DISTRIBUTED REPLICATED", converted)
            elif _DISTRIBUTED_RANDOMLY.search(converted):
                converted = sub_first(_DISTRIBUTED_RANDOMLY, comp_ts + "\n" + "DISTRIBUTED RANDOMLY", converted)
            elif _PARTITION_BY.search(converted):
                converted = sub_first(_PARTITION_BY, comp_ts + "\n" + "PARTITION BY", converted)
            else:
                converted += "\n" + comp_ts

        # AS <query> special case (reposition the compression/tablespace clause)
        converted = move_before_as_query(comp_ts, converted)

        # datatype mapping (M5)
        datatype_result = do_datatype_conversion([converted], ctx)
        datatype_v2_result = do_datatype_conversion_v2(datatype_result, ctx)

        return "\n" + "\n".join(datatype_v2_result) + ";" + "\n"

    # ------------------------------------------------------------------ #
    def _rename_prefix(self):
        """ALTER TABLE ... RENAME TO <vt2hd_<ts>_name> prefix (drop-before-create=rename).

        Mirrors the Java 63-byte guard for child-partition table names (the rename
        target must leave room for the Greenplum '_..._prt_p_...' child suffix).
        """
        table_name = string_utility.get_table_name(self.schema_table_name)
        child_partition_suffix = "_xxx_prt_p_20230920"
        renamed_header = "vt2hd_%s_" % log_utility.get_current_date_time_single_short()
        if len(renamed_header) + len(table_name) + len(child_partition_suffix) > 63:
            sep = "__"
            partial = 63 - len(child_partition_suffix) - len(renamed_header) - len(sep)
            half = partial // 2
            renamed = "%s%s%s%s" % (
                renamed_header, table_name[:half], sep, table_name[len(table_name) - half:])
        else:
            renamed = "%s%s" % (renamed_header, table_name)
        return "ALTER TABLE IF EXISTS %s RENAME TO %s; \n" % (self.schema_table_name, renamed)

    def _generate_partition_clause(self, schema_table_name, origin_part_col):
        """Config-driven PARTITION BY LIST generation from ctx.partition_rule."""
        partition_rule = self.ctx.partition_rule or {}

        applied = partition_rule.get(schema_table_name)
        if applied is None:
            all_table = partition_rule.get("all-table")
            applied = all_table.get(origin_part_col.lower()) if all_table else None
        if applied is None:
            log_utility.print_run_info_f(
                "Table [%s], does not match given conversion rule, on partition part. \n",
                schema_table_name)
            return None

        partition_type = applied.get("partition-type")
        check_utility.check_null_empty("partition-type", partition_type, str(applied))

        full_clause = ""
        if partition_type == "complex":
            full_clause = applied.get("partition-clause")
        elif partition_type == "list":
            col_name = applied.get("partition-column-name")
            check_utility.check_null_empty("partition-column-name", col_name, str(applied))
            col_type = applied.get("partition-column-type")
            check_utility.check_null_empty("partition-column-type", col_type, str(applied))
            col_value = applied.get("partition-column-value")
            check_utility.check_null_empty("partition-column-value", col_value, str(applied))

            if ("[" in col_value and "(" in col_value) or ("]" in col_value and ")" in col_value):
                log_utility.print_run_info_f(
                    "Table [%s], get a invalid partition-column-value [%s]\n",
                    schema_table_name, col_value)
                return None

            default_part = ""
            has_default = applied.get("has-default-partition")
            if has_default and str(has_default).lower() == "true":
                default_part = "DEFAULT PARTITION other"

            part_clause = ""
            if "[" in col_value or "(" in col_value:
                start_end = col_value.replace("[", "").replace("]", "").replace(
                    "(", "").replace(")", "").split(",")
                if len(start_end) != 2:
                    log_utility.print_run_info_f(
                        "Table [%s], get a invalid partition-column-value [%s]\n",
                        schema_table_name, col_value)
                    return None
                check_utility.check_numeric("partition-column-value", start_end[0], col_value)
                check_utility.check_numeric("partition-column-value", start_end[1], col_value)
                start_value = int(start_end[0]) if "[" in col_value else int(start_end[0]) + 1
                end_value = int(start_end[1]) if "]" in col_value else int(start_end[1]) - 1
                parts = []
                for i in range(start_value, end_value + 1):
                    if col_type.lower() == "string":
                        parts.append("PARTITION p_%d VALUES ('%d')," % (i, i))
                    else:
                        parts.append("PARTITION p_%d VALUES (%d)," % (i, i))
                part_clause = "\n".join(parts)
            else:
                parts = []
                for v in col_value.split(","):
                    if col_type.lower() == "string":
                        parts.append("PARTITION p_%s VALUES ('%s')," % (v, v))
                    else:
                        parts.append("PARTITION p_%s VALUES (%d)," % (v, int(v)))
                part_clause = "\n".join(parts)

            if not default_part:
                part_clause = part_clause[: part_clause.strip().rfind(",")]
            else:
                part_clause += "\n" + default_part

            full_clause = "PARTITION BY LIST (" + col_name + ")" + "\n" + "(" + "\n" + part_clause + "\n" + ")"

        return full_clause
