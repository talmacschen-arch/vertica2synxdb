"""Tests for the M5 SQL rewrite engine (sqlprocess).

Rule fixtures below are copied verbatim from the real production general-config
(``config/v2h.json``) so these double as a regression corpus for the engine.
"""

from vertica2synxdb.context import JobContext
from vertica2synxdb.sqlprocess import converter, script_reader


# --- real production rule fixtures ------------------------------------------ #
DATATYPE_MAP = [
    {"match-type": "regex", "from": r"\sint(,|\s|\))", "to": " bigint$1"},
    {"match-type": "regex", "from": r"\sdatetime(,|\s|\))", "to": " timestamp$1"},
]

DATATYPE_MAP_V2 = [{
    "description": "collateC: add collate C for string datatype",
    "mapping-rule-logic": "once",
    "mapping-rule-list": [
        {"match-type": "regex", "from": r"(?i)\svarchar(\s*\(\s*\d+\s*\))", "to": ' varchar$1 collate "C" '},
        {"match-type": "regex", "from": r"(?i)\schar(\s*\(\s*\d+\s*\))", "to": ' char$1 collate "C" '},
        {"match-type": "regex", "from": r"(?i)\svarchar(?!\s*\()(,|\s|\))", "to": ' varchar collate "C" $1'},
        {"match-type": "regex", "from": r"(?i)\schar(?!\s*\()(,|\s|\))", "to": ' char collate "C" $1'},
        {"match-type": "regex", "from": r"(?i)\stext(,|\s|\))", "to": ' text collate "C" $1'},
    ],
}]

SF_TO_CHAR = {
    "match-type": "regex",
    "from": r"to_char\s*\(\s*\(\s*\"sysdate\"\(\)\s*-\s*(\d+)\s*\)\s*,\s*'yyyymmdd'\s*\)",
    "to": "to_char((now() - interval '$1 day'), 'yyyymmdd')",
    "scope-file-name": ".*", "scope-file-name-format": "regex",
}

SF_LEAD_CHECKCOL = {
    "match-type": "regex",
    "from": r"(lead\s*\(\s*)([^, ]+)(\s*,)(\s*\d+\s*,\s*)(\d+)(\s*\))",
    "to": "$1$2$3$4 $5::varchar $6",
    "check-column-datatype": "true",
    "check-column-datatype-trigger-condition": "char",
    "check-column-group-number": "2",
    "scope-file-name": ".*", "scope-file-name-format": "regex",
}

SCHEMA_MAP = [
    {"match-type": "string", "from": "xx1.", "to": "yy1."},
    {"match-type": "regex", "from": "xx2.", "to": "yy2."},
]


# --------------------------------------------------------------------------- #
# script_reader                                                               #
# --------------------------------------------------------------------------- #
def test_script_reader_splits_on_semicolon_and_comment(tmp_path):
    f = tmp_path / "s.sql"
    f.write_text("create table t (\n  c1 int\n);\nselect 1;\n-- a comment\nselect 2")
    blocks = script_reader.read(str(f), JobContext())
    assert blocks == [
        "create table t (\n  c1 int\n);\n",
        "select 1;\n",
        "-- a comment\n",
        "select 2\n",
    ]


def test_script_reader_empty_file(tmp_path):
    f = tmp_path / "e.sql"
    f.write_text("")
    assert script_reader.read(str(f), JobContext()) == []


# --------------------------------------------------------------------------- #
# datatype-map                                                                #
# --------------------------------------------------------------------------- #
def test_datatype_int_and_datetime():
    c = JobContext()
    c.datatype = DATATYPE_MAP
    out = converter.do_datatype_conversion(["a1 int, a2 datetime)"], c)
    assert out == ["a1 bigint, a2 timestamp)"]


def test_datatype_no_rules_is_identity():
    c = JobContext()  # ctx.datatype defaults to None
    assert converter.do_datatype_conversion(["x int"], c) == ["x int"]


# --------------------------------------------------------------------------- #
# datatype-map-v2 (collate C), gated by do_add_collate_c                      #
# --------------------------------------------------------------------------- #
def test_datatype_v2_collate_added_only_when_enabled():
    c = JobContext()
    c.datatype_v2 = DATATYPE_MAP_V2

    c.do_add_collate_c = False
    assert converter.do_datatype_conversion_v2(["c1 varchar(10),"], c) == ["c1 varchar(10),"]

    c.do_add_collate_c = True
    out = converter.do_datatype_conversion_v2(["c1 varchar(10),"], c)[0]
    assert 'collate "C"' in out
    assert "varchar(10)" in out


def test_datatype_v2_none_returns_input_unchanged():
    c = JobContext()  # datatype_v2 is None
    stmts = ["c1 varchar(10),"]
    assert converter.do_datatype_conversion_v2(stmts, c) is stmts


# --------------------------------------------------------------------------- #
# sql-function rules                                                          #
# --------------------------------------------------------------------------- #
def test_function_to_char_sysdate():
    c = JobContext()
    c.sql_functions = [SF_TO_CHAR]
    out = converter.do_function_conversion(
        "any.sql", ["""to_char(("sysdate"() - 3), 'yyyymmdd')"""], c)
    assert out == ["to_char((now() - interval '3 day'), 'yyyymmdd')"]


def test_function_check_column_datatype_triggers_on_char_type():
    c = JobContext()
    c.sql_functions = [SF_LEAD_CHECKCOL]
    # column declared as a char-family type -> rewrite fires
    c.all_create_table_stmts = ["create table t (is_flow_ivr varchar(60) )"]
    out = converter.do_function_conversion("any.sql", ["select lead(is_flow_ivr,7,0) from t"], c)
    assert out == ["select lead(is_flow_ivr,7, 0::varchar ) from t"]


def test_function_check_column_datatype_skips_on_non_char_type():
    c = JobContext()
    c.sql_functions = [SF_LEAD_CHECKCOL]
    # column is int -> trigger condition "char" not met -> no rewrite
    c.all_create_table_stmts = ["create table t (is_flow_ivr int )"]
    stmt = "select lead(is_flow_ivr,7,0) from t"
    assert converter.do_function_conversion("any.sql", [stmt], c) == [stmt]


def test_function_scope_file_name_gate():
    c = JobContext()
    rule = dict(SF_TO_CHAR)
    rule["scope-file-name"] = r"only_this\.sql"
    c.sql_functions = [rule]
    src = """to_char(("sysdate"() - 3), 'yyyymmdd')"""
    # file name does not match scope -> rule skipped
    assert converter.do_function_conversion("other.sql", [src], c) == [src]
    # file name matches scope -> rule applies
    assert converter.do_function_conversion("only_this.sql", [src], c) == [
        "to_char((now() - interval '3 day'), 'yyyymmdd')"]


# --------------------------------------------------------------------------- #
# schema-map                                                                  #
# --------------------------------------------------------------------------- #
def test_schema_map_string_and_regex():
    c = JobContext()
    c.schema_map = SCHEMA_MAP
    out = converter.do_schema_map_conversion(["select * from xx1.t1, xx2.t2"], c)
    assert out == ["select * from yy1.t1, yy2.t2"]


def test_schema_map_to_account_two_part():
    c = JobContext()
    c.schema_map_to_account = "ACC"
    out = converter.do_schema_map_conversion(["select from a.b"], c)
    assert out == ["select from ACC.b"]


def test_schema_map_to_account_three_part():
    c = JobContext()
    c.schema_map_to_account = "ACC"
    out = converter.do_schema_map_conversion(["x from db.sch.tab"], c)
    assert out == ["x from ACC.sch.tab"]


# --------------------------------------------------------------------------- #
# include-table -> target-table                                              #
# --------------------------------------------------------------------------- #
def test_table_map_conversion_in_the_middle():
    c = JobContext()
    c.include_table = "schema1.table1"
    c.target_table = "newtab"
    out = converter.do_table_map_conversion_one_stmt(
        "select * from schema1.table1 where x=1", c)
    assert out == "select * from schema1.newtab where x=1"


def test_table_map_conversion_noop_without_config():
    c = JobContext()  # include/target None
    stmt = "select * from schema1.table1"
    assert converter.do_table_map_conversion_one_stmt(stmt, c) == stmt


# --------------------------------------------------------------------------- #
# null::<type> processing                                                     #
# --------------------------------------------------------------------------- #
def test_null_processing_rewrites_cast_type():
    c = JobContext()
    c.column_datatype_map = {"mycol": "numeric(19,2)"}
    out = converter.do_null_processing(["select null::int as mycol from t"], c)
    assert out == ["select null::numeric(19,2) as mycol from t"]


def test_null_processing_no_map_is_identity():
    c = JobContext()  # column_datatype_map None
    stmts = ["select null::int as mycol"]
    assert converter.do_null_processing(stmts, c) is stmts


def test_null_processing_uppercase_null_is_skipped_faithfully():
    # Java guards on a case-sensitive contains("null::"); "NULL::" is not rewritten.
    c = JobContext()
    c.column_datatype_map = {"mycol": "numeric(19,2)"}
    stmt = "select NULL::int as mycol from t"
    assert converter.do_null_processing([stmt], c) == [stmt]


def test_null_processing_uppercase_as_not_rewritten_faithfully():
    # Found case-insensitively (groups extracted) but rewritten with a
    # case-sensitive replaceFirst, so "AS" prevents the actual substitution.
    c = JobContext()
    c.column_datatype_map = {"mycol": "numeric(19,2)"}
    stmt = "select null::int AS mycol from t"
    assert converter.do_null_processing([stmt], c) == [stmt]
