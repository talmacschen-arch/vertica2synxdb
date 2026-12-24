"""Tests for the python-script conversion helpers added in M9a.

Ported targets (SQLConverter):
  get_table_names / get_var_def / do_schema_map_conversion_on_python_stmt /
  do_python_element_conversion / do_python_extra_conversion /
  do_extra_drop_partition_change_conversion.

Each test asserts the *business intent* (what the rewrite must produce), not just
that a call returns non-empty — i.e. if the porting logic were wrong the test
would fail. The full-file .expect-corpus regression lives with the job port (M9b);
here we pin the converter units directly.
"""

from vertica2synxdb.context import JobContext
from vertica2synxdb.sqlprocess import converter


def _ctx():
    return JobContext()


# --- get_table_names ----------------------------------------------------------

def test_get_table_names_all_paths():
    ctx = _ctx()
    # one extracted SQL statement per list element (how the job feeds it); tokens
    # are space-separated as in real embedded SQL, so names are not glued to \n/(.
    stmts = [
        "create table sch.tcreate ( c int ) ;",
        "create local temporary table sch.ttmp ( c int ) ;",
        "insert into sch.ttarget select 1 ;",
        "select x from sch.tsrc a join sch.tjoin b on 1 = 1 ;",
        "select 1 from dual ;",
        "select 1 from ( select 1 ) x ;",
        "select 1 from barename ;",
        "insert into %(TBVAR)s select 1 ;",
        "select 1 from sch.tcommented -- trailing comment\n",
    ]

    converter.get_table_names(stmts, ctx)

    assert ctx.get_all_create_table_names() == {"sch.tcreate", "sch.ttmp"}
    assert ctx.get_all_data_table_names() == {
        "sch.ttarget", "sch.tsrc", "sch.tjoin", "%(TBVAR)s", "sch.tcommented",
    }


def test_get_table_names_skips_bare_and_dual():
    ctx = _ctx()
    # bare name (no schema) and 'dual' must never be recorded as data tables
    converter.get_table_names(["select 1 from dual ;", "select 1 from barename ;"], ctx)
    assert ctx.get_all_data_table_names() == set()
    assert ctx.get_all_create_table_names() == set()


# --- get_var_def --------------------------------------------------------------

def test_get_var_def_found():
    ctx = _ctx()
    stmts = [
        "name = 'job1'",
        '    ARG_OPTIME = "20240101"',
        "other = 1",
    ]
    assert converter.get_var_def("%(ARG_OPTIME)s", stmts, ctx) == "20240101"


def test_get_var_def_not_found_returns_empty():
    ctx = _ctx()
    assert converter.get_var_def("%(MISSING)s", ["x = 1"], ctx) == ""


# --- do_schema_map_conversion_on_python_stmt ----------------------------------

def test_schema_map_on_python_stmt_rewrites_schema():
    ctx = _ctx()
    ctx.do_schema_map_of_script = "true"
    ctx.source_warehouse = "WH1"
    ctx.schema_table_name_map = {"WH1": {"csap.tbl": "newschema"}}

    out = converter.do_schema_map_conversion_on_python_stmt(
        ["select * from csap.tbl where 1 = 1"], ctx)
    assert out == ["select * from newschema.tbl where 1 = 1"]


def test_schema_map_on_python_stmt_end_of_line_variant():
    ctx = _ctx()
    ctx.do_schema_map_of_script = "true"
    ctx.source_warehouse = "WH1"
    ctx.schema_table_name_map = {"WH1": {"csap.tbl": "newschema"}}

    # from2 handles the schema.table that ends the string
    out = converter.do_schema_map_conversion_on_python_stmt(
        ["select * from csap.tbl"], ctx)
    assert out == ["select * from newschema.tbl"]


def test_schema_map_on_python_stmt_disabled_returns_input():
    ctx = _ctx()
    ctx.do_schema_map_of_script = "false"
    ctx.source_warehouse = "WH1"
    ctx.schema_table_name_map = {"WH1": {"csap.tbl": "newschema"}}
    src = ["select * from csap.tbl where 1 = 1"]
    assert converter.do_schema_map_conversion_on_python_stmt(src, ctx) is src


def test_schema_map_on_python_stmt_unknown_warehouse_untouched():
    ctx = _ctx()
    ctx.do_schema_map_of_script = "true"
    ctx.source_warehouse = "WH_OTHER"
    ctx.schema_table_name_map = {"WH1": {"csap.tbl": "newschema"}}
    out = converter.do_schema_map_conversion_on_python_stmt(
        ["select * from csap.tbl x"], ctx)
    assert out == ["select * from csap.tbl x"]


def _map_ctx(names):
    ctx = _ctx()
    ctx.do_schema_map_of_script = "true"
    ctx.source_warehouse = "WH1"
    ctx.schema_table_name_map = {"WH1": names}
    return ctx


def test_schema_map_on_python_stmt_only_tries_names_in_the_line(monkeypatch):
    # The real map has 3694 names. Trying each of them on each line took minutes.
    names = {"csap.tbl_%d" % i: "newschema" for i in range(1000)}
    calls = []
    replace_all = converter.java_regex.replace_all
    monkeypatch.setattr(converter.java_regex, "replace_all",
                        lambda *a, **k: calls.append(a) or replace_all(*a, **k))
    out = converter.do_schema_map_conversion_on_python_stmt(
        ["x = 1", "from CSAP.Tbl_999 a"], _map_ctx(names))
    assert out == ["x = 1", "from newschema.Tbl_999 a"]
    # tbl_9, tbl_99 and tbl_999 occur in the line, with two regexes each
    assert len(calls) == 6


def test_schema_map_on_python_stmt_applies_a_rule_to_the_result_of_another():
    ctx = _map_ctx({"csap.tbl": "mid", "mid.tbl": "last"})
    assert converter.do_schema_map_conversion_on_python_stmt(
        ["from csap.tbl a"], ctx) == ["from last.tbl a"]


def test_schema_map_on_python_stmt_name_with_regex_characters():
    ctx = _map_ctx({"csap.tbl_[0-9]+x": "newschema"})
    assert converter.do_schema_map_conversion_on_python_stmt(
        ["from csap.tbl_12x a"], ctx) == ["from newschema.tbl_12x a"]


# --- do_python_element_conversion ---------------------------------------------

def _dsn_elements():
    return {
        "import-name": [],
        "variable-name": [],
        "DSN-name": [
            {"from": "'(?i)VerticaDM'", "to": "'SynxCloudVersion'", "match-type": "regex"},
        ],
        "python-function": [],
    }


def test_python_element_conversion_inserts_connection():
    ctx = _ctx()
    ctx.python_elements = _dsn_elements()
    src = [
        "try:",
        "    verticaRP='VerticaDM'",
        "    query=vQueryExe(verticasql,name,verticaRP,dates,taskPosition)",
    ]
    out = converter.do_python_element_conversion("f.py", src, ctx)
    assert out == [
        'taskPosition=""',
        'conn=""',
        "try:",
        "    hdRP='SynxCloudVersion'",
        "    conn=gethdConn(name,hdRP,conn,dates,taskPosition)",
        "    query=vQueryExe(verticasql,name,conn,dates,taskPosition)",
    ]


def test_python_element_conversion_short_circuits_when_already_connected():
    ctx = _ctx()
    ctx.python_elements = _dsn_elements()
    # a script that already calls gethdConn must be returned after phase-1 only
    src = [
        "conn=gethdConn(name,hdRP,conn,dates,taskPosition)",
        "    query=vQueryExe(verticasql,name,conn,dates,taskPosition)",
    ]
    out = converter.do_python_element_conversion("f.py", src, ctx)
    assert out == src  # no conn=""/taskPosition="" injected


def test_python_element_conversion_dest_dsn_override():
    ctx = _ctx()
    ctx.python_elements = _dsn_elements()
    ctx.dest_dsn_name = "MyAccountDSN"
    src = ["conn=gethdConn()", "x='VerticaDM'"]
    converter.do_python_element_conversion("f.py", src, ctx)
    # the DSN-name 'to' is rewritten to the account-specific value, quoted
    assert ctx.python_elements["DSN-name"][0]["to"] == "'MyAccountDSN'"


# --- do_python_extra_conversion -----------------------------------------------

def test_python_extra_conversion_mysql_alert_conn():
    ctx = _ctx()
    src = ["    hdExe(hdsql,name,MySql_csapdmcfg,dates,taskPosition)"]
    out = converter.do_python_extra_conversion("f.py", src, ctx)
    assert out == [
        '    alert_conn=""',
        "    alert_conn=gethdConn(name, 'MySql_csapdmcfg', alert_conn, dates, taskPosition)",
        "    hdExe(hdsql, name, alert_conn, dates, taskPosition)",
    ]


def test_python_extra_conversion_passthrough():
    ctx = _ctx()
    src = ["x = 1", "# MySql_csapdmcfg in a comment Exe("]
    assert converter.do_python_extra_conversion("f.py", src, ctx) == src


# --- do_extra_drop_partition_change_conversion --------------------------------

def test_drop_partition_change_to_add_and_truncate():
    ctx = _ctx()
    src = ["    hdExe('''drop_partition('sch.tbl','20240101')''' % vars())"]
    out = converter.do_extra_drop_partition_change_conversion("f.py", src, ctx)
    assert out == [
        "    hdExe('''add_partition('sch.tbl','20240101')''' % vars())",
        "    hdExe('''alter table sch.tbl truncate partition p_20240101 '''% vars())",
    ]


def test_drop_partition_change_passthrough():
    ctx = _ctx()
    src = ["    hdExe('''select 1''' % vars())"]
    assert converter.do_extra_drop_partition_change_conversion("f.py", src, ctx) == src
