"""DDL object model, ported from com.hashdata.vt2hd.migrate.schema.ddl.

Each Vertica EXPORT_OBJECTS statement is parsed into a DDLObj subclass whose
``convert()`` emits the target (SynxDB/Cloudberry) SQL. ``convert()`` is the one
render contract (the Java base had no separate render interface; ``toString`` was
debug-only). Dispatch to the right subclass is ``converter.do_parse``.

Namespace note (Vertica 25.x): EXPORT_OBJECTS on V25 prints three-part names
``<namespace>.<schema>.<table>`` (default namespace ``default_namespace``). The
Java original targeted an older Vertica that emitted two-part ``schema.table``,
so stripping the namespace prefix is a V25-specific pre-pass handled in
``do_native_conversion`` (the version-sensitive layer), not inside each DDLObj.
"""

from .ddl_obj import DDLObj
from .raw_ddl import RawDDL
from .comment_table_ddl import CommentTableDDL
from .comment_column_ddl import CommentColumnDDL
from .alter_table_ddl import AlterTableDDL
from .create_projection_ddl import CreateProjectionDDL
from .create_table_ddl import CreateTableDDL
from .create_temporary_table_ddl import CreateTemporaryTableDDL
from .create_function_ddl import CreateFunctionDDL
from .ksafe_ddl import KSafeDDL

__all__ = [
    "DDLObj",
    "RawDDL",
    "CommentTableDDL",
    "CommentColumnDDL",
    "AlterTableDDL",
    "CreateProjectionDDL",
    "CreateTableDDL",
    "CreateTemporaryTableDDL",
    "CreateFunctionDDL",
    "KSafeDDL",
]
