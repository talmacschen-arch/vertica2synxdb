"""Tests for the DDL object model (M6a), ported alongside migrate/schema/ddl/*.

These assert the render contract (convert()) of the simple/passthrough DDL
classes against the Java behaviour. Business intent verified: an ALTER TABLE that
adds a PRIMARY KEY must be dropped (not emitted to the target), regardless of
whitespace/newlines; everything else must pass through byte-for-byte.
"""

from vertica2synxdb.context import JobContext
from vertica2synxdb.sqlprocess.ddl import (
    DDLObj,
    RawDDL,
    CommentTableDDL,
    AlterTableDDL,
)


def _ctx():
    return JobContext()


def test_base_ddlobj_passthrough():
    d = DDLObj(_ctx())
    d.parse("anything at all;")
    assert d.convert() == "anything at all;"


def test_raw_ddl_passthrough_comment():
    d = RawDDL(_ctx())
    d.parse("-- this is a comment line")
    assert d.convert() == "-- this is a comment line"


def test_raw_ddl_passthrough_verbatim():
    # RawDDL must not add/trim newlines (the Java version's newline-append is
    # commented out and deliberately not ported).
    d = RawDDL(_ctx())
    d.parse("SELECT 1;\n")
    assert d.convert() == "SELECT 1;\n"


def test_comment_table_passthrough():
    d = CommentTableDDL(_ctx())
    stmt = "COMMENT ON TABLE v2s_m6.rep_sales IS '代表表_销售_vt';"
    d.parse(stmt)
    assert d.convert() == stmt


def test_alter_table_with_primary_key_dropped():
    d = AlterTableDDL(_ctx())
    d.parse("ALTER TABLE s.t ADD CONSTRAINT C_PRIMARY PRIMARY KEY (c1);")
    assert d.convert() == ""


def test_alter_table_primary_key_across_newlines_dropped():
    # whitespace (incl. newlines) collapsed before the match
    d = AlterTableDDL(_ctx())
    d.parse("ALTER TABLE s.t ADD CONSTRAINT c\n  PRIMARY\n  KEY (c1);")
    assert d.convert() == ""


def test_alter_table_non_pk_passthrough():
    d = AlterTableDDL(_ctx())
    stmt = "ALTER TABLE s.t ADD COLUMN c3 int;"
    d.parse(stmt)
    assert d.convert() == stmt


def test_alter_table_lowercase_primary_key_not_matched():
    # Java match is case-sensitive on upper-case "PRIMARY KEY"; lowercase passes
    # through (EXPORT_OBJECTS always emits upper-case, so this preserves fidelity).
    d = AlterTableDDL(_ctx())
    stmt = "ALTER TABLE s.t ADD CONSTRAINT c primary key (c1);"
    d.parse(stmt)
    assert d.convert() == stmt
