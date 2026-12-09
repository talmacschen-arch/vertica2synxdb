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
    CommentColumnDDL,
    AlterTableDDL,
    CreateProjectionDDL,
    CreateTemporaryTableDDL,
    CreateFunctionDDL,
    KSafeDDL,
)

_TEMP_TABLE = """CREATE local temporary table t_tmp
(
 c1 varchar(8),
 c2 varchar(10)
)
ON COMMIT PRESERVE ROWS
ORDER BY c1
SEGMENTED BY hash(c1) ALL NODES"""

# A two-part (namespace-stripped) SEGMENTED super projection, as it looks after
# do_native_conversion's V25 namespace pre-pass. hash() lists table.col columns.
_PROJ_SEGMENTED = """CREATE PROJECTION v2s_m6.rep_sales_super /*+basename(rep_sales),createtype(L)*/
(
 id,
 statis_month
)
AS
 SELECT rep_sales.id,
        rep_sales.statis_month
 FROM v2s_m6.rep_sales
 ORDER BY rep_sales.id
SEGMENTED BY hash(rep_sales.id, rep_sales.statis_month, rep_sales.amount, rep_sales.qty, rep_sales.price, rep_sales.is_active, rep_sales.code, rep_sales.biz_date) ALL NODES;"""

_PROJ_UNSEGMENTED = """CREATE PROJECTION v2s_m6.rep_sales_unseg
(
 id,
 statis_month
)
AS
 SELECT rep_sales.id,
        rep_sales.statis_month
 FROM v2s_m6.rep_sales
 ORDER BY rep_sales.id
UNSEGMENTED ALL NODES;"""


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


# --- CreateProjectionDDL -------------------------------------------------------

def test_projection_segmented_extracts_distribution_key():
    d = CreateProjectionDDL(_ctx())
    d.parse(_PROJ_SEGMENTED)
    assert d.schema_projection_name == "v2s_m6.rep_sales_super"
    assert d.schema_table_name == "v2s_m6.rep_sales"
    # de-duped, table-prefix stripped (business intent: this is the DISTRIBUTED BY
    # column list injected into the matching CreateTableDDL)
    assert d.segmented_by == "id,statis_month,amount,qty,price,is_active,code,biz_date"
    # projection statement itself is dropped on the target
    assert d.convert() == ""


def test_projection_unsegmented_has_no_distribution_key():
    d = CreateProjectionDDL(_ctx())
    d.parse(_PROJ_UNSEGMENTED)
    assert d.schema_projection_name == "v2s_m6.rep_sales_unseg"
    assert d.schema_table_name == "v2s_m6.rep_sales"
    assert d.segmented_by is None  # UNSEGMENTED -> no distribution source
    assert d.convert() == ""


# --- CommentColumnDDL ----------------------------------------------------------

def test_comment_column_parse_fields():
    d = CommentColumnDDL(_ctx())
    d.parse('COMMENT ON COLUMN v2s_m6.rep_sales_super."statis_month" IS \'统计月份\';')
    assert d.schema_name == "v2s_m6"
    assert d.table_name == "rep_sales_super"
    assert d.col_name == '"statis_month"'


def test_comment_column_lowercases_column_name():
    d = CommentColumnDDL(_ctx())
    d.parse('COMMENT ON COLUMN v2s_m6.rep_sales."STATIS_MONTH" IS \'月份\';')
    # no projection remap (origin==table); column name must be lowercased
    assert d.convert() == 'COMMENT ON COLUMN v2s_m6.rep_sales."statis_month" IS \'月份\';'


def test_comment_column_remaps_projection_to_table_via_adjust():
    d = CommentColumnDDL(_ctx())
    d.parse('COMMENT ON COLUMN v2s_m6.rep_sales_super."amount" IS \'金额\';')
    # second round found the real table and set it
    d.adjust_schema_table_name("v2s_m6.rep_sales")
    assert d.convert() == 'COMMENT ON COLUMN v2s_m6.rep_sales."amount" IS \'金额\';'


def test_comment_column_remaps_via_desuffixed_table_name():
    # second round rewrote table_name (projection _super -> real table) without a
    # schema_table_name_new; the origin!=table branch rewrites the name.
    d = CommentColumnDDL(_ctx())
    d.parse('COMMENT ON COLUMN v2s_m6.rep_sales_super."amount" IS \'金额\';')
    d.table_name = "rep_sales"
    assert d.convert() == 'COMMENT ON COLUMN v2s_m6.rep_sales."amount" IS \'金额\';'


# --- KSafeDDL / CreateFunctionDDL (dropped) ------------------------------------

def test_ksafe_dropped():
    d = KSafeDDL(_ctx())
    d.parse("SELECT MARK_DESIGN_KSAFE(1);")
    assert d.convert() == ""


def test_create_function_dropped():
    d = CreateFunctionDDL(_ctx())
    d.parse("CREATE FUNCTION public.f(x int) RETURN boolean AS BEGIN RETURN true; END;")
    assert d.convert() == ""


# --- CreateTemporaryTableDDL ---------------------------------------------------

def test_temp_table_parse():
    d = CreateTemporaryTableDDL(_ctx())
    d.parse(_TEMP_TABLE)
    assert d.schema_table_name == "t_tmp"
    assert d.segmented_by == "c1"


def test_temp_table_convert_order_by_removed_segmented_to_distributed():
    d = CreateTemporaryTableDDL(_ctx())
    d.parse(_TEMP_TABLE)
    out = d.convert()
    assert "DISTRIBUTED BY (c1)" in out
    assert "ORDER BY" not in out
    assert "SEGMENTED BY" not in out
    assert "ON COMMIT PRESERVE ROWS" in out  # preserved
    # temp-table result is not ';'-terminated (unlike CreateTableDDL)
    assert not out.rstrip().endswith(";")


def test_temp_table_v4x_randomly():
    ctx = _ctx()
    ctx.v4x = True
    d = CreateTemporaryTableDDL(ctx)
    d.parse(_TEMP_TABLE)
    out = d.convert()
    assert "DISTRIBUTED RANDOMLY" in out
    assert "DISTRIBUTED BY" not in out
