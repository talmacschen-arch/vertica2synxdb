"""Tests for SQLConverter.do_parse / do_native_conversion (M6a orchestration).

Covers three things and verifies each against business intent:
  1. do_parse dispatch — the right DDLObj subclass per keyword, in the Java order
     (the load-bearing case: CREATE LOCAL TEMPORARY TABLE must NOT be routed to
     CreateTableDDL even though it is checked later).
  2. the V25 namespace pre-pass — three/four-part names normalized to two-part,
     a pre-V25 two-part dump left untouched, comment lines left verbatim.
  3. do_native_conversion end-to-end over the real V25 EXPORT_OBJECTS fixture,
     plus a focused test that pins the deterministic distribution-key rule
     (M6 design §8.4): an UNSEGMENTED projection listed after the SEGMENTED super
     projection must NOT null out the super's key (the Java traversal-order bug).
"""

import os

from vertica2synxdb.context import JobContext
from vertica2synxdb.sqlprocess import converter, script_reader
from vertica2synxdb.sqlprocess.ddl import (
    RawDDL,
    CreateTableDDL,
    CommentTableDDL,
    CommentColumnDDL,
    CreateProjectionDDL,
    CreateTemporaryTableDDL,
    CreateFunctionDDL,
    KSafeDDL,
    AlterTableDDL,
)

_FIXTURE = os.path.join(
    os.path.dirname(__file__), "fixtures", "vertica_export", "rep_schema_v25.sql")


def _ctx():
    return JobContext()


# --- do_parse dispatch ---------------------------------------------------------

def test_do_parse_dispatch_by_keyword():
    ctx = _ctx()
    cases = [
        ("-- a comment", RawDDL),
        ("CREATE TABLE s.t (c int);", CreateTableDDL),
        ("COMMENT ON TABLE s.t IS 'x';", CommentTableDDL),
        ("COMMENT ON COLUMN s.t.c IS 'x';", CommentColumnDDL),
        ("CREATE PROJECTION s.t_super AS SELECT 1 FROM s.t SEGMENTED BY hash(c) ALL NODES;",
         CreateProjectionDDL),
        ("SELECT MARK_DESIGN_KSAFE(1);", KSafeDDL),
        ("CREATE FUNCTION s.f() RETURN int AS BEGIN RETURN 1; END;", CreateFunctionDDL),
        ("ALTER TABLE s.t ADD COLUMN c int;", AlterTableDDL),
        ("SELECT 1;", RawDDL),  # unmatched -> passthrough
    ]
    for stmt, cls in cases:
        obj = converter.do_parse(stmt, ctx)
        assert isinstance(obj, cls), "%s -> %s, expected %s" % (
            stmt, type(obj).__name__, cls.__name__)
        assert obj.stmt == stmt  # parse recorded the raw statement


def test_do_parse_temp_table_not_routed_to_create_table():
    # Order-sensitive: 'CREATE LOCAL TEMPORARY TABLE' does not contain the
    # substring 'CREATE TABLE', so it must reach the temp-table branch.
    ctx = _ctx()
    stmt = "CREATE LOCAL TEMPORARY TABLE t (c int) ON COMMIT PRESERVE ROWS;"
    assert isinstance(converter.do_parse(stmt, ctx), CreateTemporaryTableDDL)


def test_do_parse_keyword_match_is_whitespace_and_case_insensitive():
    ctx = _ctx()
    # newline between CREATE and TABLE + lower case -> still CreateTableDDL
    obj = converter.do_parse("create\n  table s.t (c int);", ctx)
    assert isinstance(obj, CreateTableDDL)


# --- namespace pre-pass --------------------------------------------------------

def test_detect_namespace_v25_three_part():
    stmts = ["CREATE TABLE default_namespace.v2s_m6.rep_sales (c int);"]
    assert converter._detect_source_namespace(stmts) == "default_namespace"


def test_detect_namespace_none_for_two_part_dump():
    # Pre-V25 / Java-era two-part names -> no namespace -> stripping is skipped.
    stmts = ["CREATE TABLE v2s_m6.rep_sales (c int);"]
    assert converter._detect_source_namespace(stmts) is None


def test_strip_namespace_all_name_shapes():
    ns = "default_namespace"
    assert converter._strip_namespace(
        "CREATE SCHEMA default_namespace.v2s_m6;", ns) == "CREATE SCHEMA v2s_m6;"
    assert converter._strip_namespace(
        "CREATE TABLE default_namespace.v2s_m6.rep_sales (c int);", ns) \
        == "CREATE TABLE v2s_m6.rep_sales (c int);"
    # four-part COMMENT ON COLUMN (ns.schema.table.col) -> three-part
    assert converter._strip_namespace(
        "COMMENT ON COLUMN default_namespace.v2s_m6.rep_sales.statis_month IS 'm';", ns) \
        == "COMMENT ON COLUMN v2s_m6.rep_sales.statis_month IS 'm';"


def test_strip_namespace_leaves_similar_identifier_alone():
    # word boundary + trailing dot: 'default_namespace_bak.' must not be stripped
    ns = "default_namespace"
    s = "CREATE TABLE default_namespace_bak.s.t (c int);"
    assert converter._strip_namespace(s, ns) == s


# --- do_native_conversion: deterministic distribution key ----------------------

def test_distribution_key_super_wins_over_trailing_unsegmented():
    # The exact Java traversal-order bug shape: UNSEGMENTED projection listed AFTER
    # the SEGMENTED super projection. The super's key must survive (design §8.4).
    ctx = _ctx()
    stmts = [
        "CREATE TABLE s.t\n(\n a int,\n b int\n);",
        "CREATE PROJECTION s.t_super /*+basename(t)*/\n(a, b)\nAS\n SELECT t.a, t.b\n"
        " FROM s.t\n ORDER BY t.a\nSEGMENTED BY hash(t.a) ALL NODES;",
        "CREATE PROJECTION s.t_unseg\n(a, b)\nAS\n SELECT t.a, t.b\n FROM s.t\n"
        " ORDER BY t.a\nUNSEGMENTED ALL NODES;",
    ]
    out = "\n".join(converter.do_native_conversion(stmts, ctx))
    assert "DISTRIBUTED BY (a)" in out
    assert "DISTRIBUTED RANDOMLY" not in out
    # projections dropped
    assert "CREATE PROJECTION" not in out


def test_distribution_key_first_segmented_when_no_super():
    ctx = _ctx()
    # FROM on its own line, as real EXPORT_OBJECTS emits it (CreateProjectionDDL's
    # FROM regex reads to end-of-line).
    stmts = [
        "CREATE TABLE s.t (a int, b int);",
        "CREATE PROJECTION s.t_b0\nAS\n SELECT t.a\n FROM s.t\nSEGMENTED BY hash(t.a) ALL NODES;",
        "CREATE PROJECTION s.t_b1\nAS\n SELECT t.b\n FROM s.t\nSEGMENTED BY hash(t.b) ALL NODES;",
    ]
    out = "\n".join(converter.do_native_conversion(stmts, ctx))
    assert "DISTRIBUTED BY (a)" in out  # first SEGMENTED projection wins
    assert "DISTRIBUTED BY (b)" not in out


def test_table_with_only_unsegmented_projection_gets_no_distribution_clause():
    ctx = _ctx()
    stmts = [
        "CREATE TABLE s.t (a int);",
        "CREATE PROJECTION s.t_super AS SELECT t.a FROM s.t UNSEGMENTED ALL NODES;",
    ]
    out = "\n".join(converter.do_native_conversion(stmts, ctx))
    assert "DISTRIBUTED" not in out  # no key source -> target default distribution


# --- do_native_conversion: comment-column projection remap ---------------------

def test_comment_column_on_projection_name_remapped_to_table():
    # Comment written against the projection NAME (not the real table) -> remapped.
    ctx = _ctx()
    stmts = [
        "CREATE TABLE s.realt (c int);",
        "CREATE PROJECTION s.prj\nAS\n SELECT realt.c\n FROM s.realt\n"
        "SEGMENTED BY hash(realt.c) ALL NODES;",
        'COMMENT ON COLUMN s.prj."c" IS \'x\';',
    ]
    out = "\n".join(converter.do_native_conversion(stmts, ctx))
    assert 'COMMENT ON COLUMN s.realt."c" IS \'x\';' in out
    assert "s.prj" not in out


# --- do_native_conversion: full V25 fixture ------------------------------------

def test_native_conversion_over_real_v25_fixture():
    ctx = _ctx()
    stmts = script_reader.read(_FIXTURE, ctx)
    out = converter.do_native_conversion(stmts, ctx)
    # per-object lookups (comment header blocks are RawDDL passthrough and noisy)
    blocks = [b for b in out if b.strip()]
    joined = "\n".join(blocks)

    # namespace stripped from every emitted DDL object
    rep_sales = next(b for b in blocks if "CREATE TABLE v2s_m6.rep_sales" in b)
    assert "default_namespace" not in rep_sales
    # deterministic distribution key from the SEGMENTED super projection, intact
    # despite the trailing UNSEGMENTED rep_sales_unseg projection
    assert ("DISTRIBUTED BY (id,statis_month,amount,qty,price,is_active,code,biz_date)"
            in rep_sales)

    # inline 'CONSTRAINT ... PRIMARY KEY (k) DISABLED' dropped from rep_pk
    rep_pk = next(b for b in blocks if "CREATE TABLE v2s_m6.rep_pk" in b)
    assert "CONSTRAINT" not in rep_pk.upper()
    assert "DISABLED" not in rep_pk.upper()
    assert "DISTRIBUTED BY (k)" in rep_pk

    # CREATE SCHEMA normalized to a plain one-part schema
    assert any(b.strip() == "CREATE SCHEMA v2s_m6;" for b in blocks)

    # projections and the KSafe marker are dropped (empty convert)
    assert "CREATE PROJECTION" not in joined
    # the only MARK_DESIGN_KSAFE left is inside the '--' header comment, never a stmt
    assert all("MARK_DESIGN_KSAFE" not in b for b in blocks if not b.lstrip().startswith("--"))

    # table + column comments preserved, bound to the real table (not projection)
    assert "COMMENT ON TABLE v2s_m6.rep_sales IS '代表表_销售_vt';" in joined
    assert "COMMENT ON COLUMN v2s_m6.rep_sales.statis_month IS '统计月份';" in joined
