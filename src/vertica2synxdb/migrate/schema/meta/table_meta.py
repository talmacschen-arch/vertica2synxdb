"""Column/table metadata, ported from migrate/schema/meta/{ColumnMeta,TableMeta}.java.

Java read column metadata via JDBC ``ResultSetMetaData`` and classified each column
with ``java.sql.Types`` integer constants (``isStringClassType`` /
``isNumberClassType``). The Python port fills ``TableMeta`` from a DB-API
``cursor.description`` instead (see ``executor.get_table_meta``); for the source
Vertica that means ``vertica_python``, whose ``description`` ``type_code`` is the
Vertica catalog type OID — **not** a JDBC ``Types`` value.

So the class-of-type test is reimplemented against the Vertica OIDs, verified on the
live 25.3 cluster (schema ``v2s_m6``) by probing ``cursor.description``:

    OID  8 / 9 / 115  -> char / varchar / long varchar   (string class, needs escape)
    OID  6 / 7 / 16   -> int / float / numeric           (number class)
    OID  5/10/11/12/13/14/15/17/20/116/117 -> bool/date/time/timestamp(/tz)/interval/
          timetz/varbinary/uuid/geometry|geography/long varbinary (neither)

Only the source side (Vertica) is ever passed through ``get_table_meta``, so only
the Vertica OID mapping is needed. ``is_string_class_type`` is the one the data
path consumes — it decides which columns ``get_escape_col_query_str`` wraps in a
backslash/newline ``replace()`` for the vsql extraction path; non-text columns
cannot contain those bytes and are left untouched. This mirrors exactly which
``java.sql.Types`` branches returned ``true`` in the original.
"""

from typing import List, Optional


# Vertica catalog type OIDs (from vertica_python cursor.description type_code),
# grouped to match the true/false pattern of the Java java.sql.Types switch.
_STRING_CLASS_OIDS = frozenset({8, 9, 115})            # char, varchar, long varchar
_NUMBER_CLASS_OIDS = frozenset({6, 7, 16})             # int(bigint), float, numeric


class ColumnMeta:
    """One column's name, type and nullability (Java ``ColumnMeta``)."""

    def __init__(
        self,
        col_name: str,
        col_sql_type: int,
        col_db_type_name: Optional[str],
        nullable_attr,
    ) -> None:
        self.col_name = col_name
        # Vertica type OID (DB-API type_code); kept under the Java field name.
        self.col_sql_type = col_sql_type
        self.col_db_type_name = col_db_type_name
        # DB-API null_ok: True (nullable), False (not null), or None (unknown).
        self.nullable_attr = nullable_attr

    def get_col_name(self) -> str:
        return self.col_name

    def get_col_sql_type(self) -> int:
        return self.col_sql_type

    def get_col_db_type_name(self) -> Optional[str]:
        return self.col_db_type_name

    def is_not_nullable(self) -> bool:
        """True only when the column is known NOT NULL (Java ``columnNoNulls``)."""
        return self.nullable_attr is False

    def is_string_class_type(self) -> bool:
        return self.col_sql_type in _STRING_CLASS_OIDS

    def is_number_class_type(self) -> bool:
        return self.col_sql_type in _NUMBER_CLASS_OIDS


class TableMeta:
    """A table's qualified name and ordered column metadata (Java ``TableMeta``)."""

    def __init__(self, table_name: str) -> None:
        self.schema_table_name = table_name
        self.cols_meta: List[ColumnMeta] = []

    def get_schema_table_name(self) -> str:
        return self.schema_table_name

    def get_cols_meta(self) -> List[ColumnMeta]:
        return self.cols_meta

    def get_col_meta_at(self, i: int) -> ColumnMeta:
        """By ordinal position (Java ``getColMeta(int)``)."""
        return self.cols_meta[i]

    def get_col_meta(self, col_name: str) -> Optional[ColumnMeta]:
        """By name, case-insensitive (Java ``getColMeta(String)``); None if absent."""
        for col_meta in self.cols_meta:
            if col_meta.get_col_name().lower() == col_name.lower():
                return col_meta
        return None

    def add_col_meta(self, col_meta: ColumnMeta) -> None:
        self.cols_meta.append(col_meta)

    def get_col_names(self) -> str:
        """Comma-joined column names, in order (Java ``getColNames``)."""
        col_name_list = ""
        for column_meta in self.cols_meta:
            col_name = column_meta.get_col_name()
            if col_name_list == "":
                col_name_list = col_name
            else:
                col_name_list += "," + col_name
        return col_name_list
