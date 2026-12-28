"""The python job must not silently pass over SQL it did not convert."""

import json
import os

import pytest

from .test_python_job import _ctx, _in, _out, _read, _write
from vertica2synxdb.migrate.application.python.application_python_migration_job import (
    ApplicationPythonMigrationJob,
)
from vertica2synxdb.migrate.application.python.conversion_check import (
    find_numeric_text_order,
    find_unconverted_sql,
    find_undistributed_temp_tables,
    find_vertica_leftovers,
)

_SQL = "select a from s.t where b = 1"


def _run(tmp_path, scripts, **over):
    """Convert ``{name: text}``; returns (job result, report lines, ctx)."""
    for name, text in scripts.items():
        _write(_in(tmp_path, name), text)
    ctx = _ctx(tmp_path, **over)
    ok = ApplicationPythonMigrationJob().do_it(ctx)
    return ok, _read(_out(ctx, "conversion_check.txt")).splitlines(), ctx


@pytest.mark.parametrize("statement", [
    'verticasql.append("""%s""")',
    'verticasql.append("%s")',
    "verticasql.append(f'''%s''')",
    "sql = '''%s'''",
    "verticasql += '''%s'''",
    "VERTICASQL.append('''%s''')",
    "cursor.execute('''%s''')",
])
def test_unrecognised_sql_is_reported_with_its_source_line(tmp_path, statement):
    ok, report, _c = _run(tmp_path, {"s.py": "import os\n\n" + statement % _SQL + "\n"})
    assert ok is True  # report only
    expected = "%s:3: SQL not converted: %s" % (_in(tmp_path, "s.py"), _SQL)
    assert expected in report


@pytest.mark.parametrize("statement", [
    "verticasql.append('''%s''' %% vars())",
    "verticasql = '''%s'''",
    "verticasql_check='''%s'''",
    "verticasql.append(\n    '''\n    %s\n    ''' %% vars())",
    "verticasql.append('''\n%s\n''')",
])
def test_converted_sql_is_not_reported(tmp_path, statement):
    text = "import os\n" + statement.replace("%%", "%").replace("%s", _SQL) + "\n"
    ok, report, _c = _run(tmp_path, {"s.py": text})
    assert ok is True
    assert report == ["nothing to review"]


@pytest.mark.parametrize("call, reported", [
    (r"regexp_replace(a, '\bx', '')", True),
    (r"regexp_like(nvl(a,'-'), 'x\\b')", True),
    (r"regexp_replace(a, '[a-b]', 'b')", False),
    (r"replace(a, '\b', '')", False),
])
def test_word_boundary_is_reported(call, reported):
    found = find_vertica_leftovers(["sql = r'''select 1,", call + " from t'''"])
    assert [(f.line, f.kind) for f in found] == (
        [(2, "Regex \\b is not a word boundary on the target")] if reported else [])


def test_each_script_is_checked_against_its_own_converted_blocks(tmp_path):
    # Same line number: converted in a.py, not in b.py.
    _ok, report, _c = _run(tmp_path, {
        "a.py": "verticasql = '''%s'''\n" % _SQL,
        "b.py": "other = '''%s'''\n" % _SQL,
    })
    assert len(report) == 1
    assert "b.py:1: SQL not converted" in report[0]


def test_vertica_syntax_left_in_converted_script_is_reported(tmp_path):
    ok, report, ctx = _run(tmp_path, {
        "s.py": "import os\nverticasql = '''select nullifzero(a) from s.t'''\n"})
    assert ok is True
    assert len(report) == 1
    line = int(report[0].split("s.py:")[1].split(":")[0])
    assert "Vertica syntax left: nullifzero(" in report[0]
    assert "nullifzero(" in _read(_out(ctx, "s.py")).splitlines()[line - 1]


def test_script_that_failed_to_convert_is_reported(tmp_path):
    _write(_in(tmp_path, "ok.py"), "x = 1\n")
    with open(_in(tmp_path, "gbk.py"), "wb") as f:
        f.write("# 中文\n".encode("gbk"))
    ok, report, _c = _run(tmp_path, {})
    assert ok is False
    assert len(report) == 1
    assert "gbk.py: conversion failed: " in report[0]


def test_report_from_an_earlier_run_is_replaced(tmp_path):
    _run(tmp_path, {"s.py": "x = '''%s'''\n" % _SQL})
    _ok, report, _c = _run(tmp_path, {"s.py": "x = 1\n"})
    assert report == ["nothing to review"]


@pytest.mark.parametrize("line", [
    "# %s" % _SQL,                         # comment
    "msg = 'please select a file'",        # prose
    "msg = 'insert failed'",
    "url = 'http://h/#x'  # delete from t",
])
def test_non_sql_is_ignored(line):
    assert find_unconverted_sql([line], []) == []


@pytest.mark.parametrize("line,found", [
    ("import vertica_python", "vertica_python"),
    ("os.system('vsql -h h -c \"x\"')", "vsql -"),
    ("c = pyodbc.connect('DSN=VerticaDM;UID=u')", "DSN=VerticaDM"),
    ("x = '''... segmented by hash(a)'''", "segmented by"),
    ("x = '''select datediff('quarter', a, b)'''", "datediff("),
])
def test_leftover_patterns(line, found):
    assert [(f.line, f.text) for f in find_vertica_leftovers(["a = 1", line])] == [(2, found)]


@pytest.mark.parametrize("line", [
    "x = '''select 1 -- was sysdate'''",   # SQL comment
    "# getdate()",                         # python comment
    "x = '''select timestampdiff_ss('day', a, b), now()'''",
    "query = hdQueryExe(verticasql_check, name)",
])
def test_clean_or_commented_code_has_no_leftovers(line):
    assert find_vertica_leftovers([line]) == []


# "@" is the cast as the rule in v2h.json writes it.
_CAST = "::numeric(10, 2)::text"

NUMBER_AS_TEXT = [
    ("select max(f@) from t", "max"),
    ("select min(coalesce(f@, '0')) from t", "min"),
    ("select max(case when a > 1 then f@ else '0' end) from t", "max"),
    ("select greatest(f@, g@) from t", "greatest"),
    ("select a from t order by f@ desc", "order by"),
    ("select a from t group by a order by sum(f)@", "order by"),
    ("select row_number() over (partition by a order by f@ desc) from t", "order by"),
    ("select a from t where f@ > g@", "comparison"),
    ("select a from t where (f / g)@ <= '5'", "comparison"),
    ("select a from t where f@ = '9'", "comparison"),
    ("select a from t where '9' < f@", "comparison"),
    ("select a from t where f@ between '1' and '20'", "comparison"),
    ("select a from t where '5' between '1' and f@", "comparison"),
    ("select a from t where f@ in ('9', '10')", "comparison"),
    ("select case when f@ > '5' then 1 end from t", "comparison"),
    # through a column alias
    ("select f@ as amt from t order by amt", "order by"),
    ("select a, f@ amt from t order by a, amt desc", "order by"),
    ("select max(x.amt) from (select f@ as amt from t) x", "max"),
    ("with x as (select a, f@ as amt from t) select a from x where amt > '5'", "comparison"),
    ("select max(amt) from (select case when a = 1 then f@ else '0' end as amt from t) x", "max"),
    ("create table x as select f@ as amt from t; select max(amt) from x", "max"),
]


@pytest.mark.parametrize("sql,how", NUMBER_AS_TEXT)
def test_number_sorted_or_compared_as_text_is_reported(sql, how):
    found = find_numeric_text_order(["import os", "x = '''", sql.replace("@", _CAST), "'''"])
    assert {(f.line, f.kind) for f in found} == {
        (3, "Number sorted or compared as text (%s)" % how)}


NUMBER_AS_TEXT_OK = [
    "select a, f@ from t order by a",
    "select sum(f@), count(f@), length(f@) from t",
    "select f@ || '%' as rate from t where a > 1 group by a, f@ order by a",
    "select max(length(f@)) from t",
    "select max(f@::float) from t",
    "select max((f@)::numeric) from t",
    "select max(cast(f@ as float)) from t",
    "select max(f::numeric(10, 2)) from t",
    "update t set c = f@ where a = 1",
    "insert into x select f@ as amt from t; select max(amt) from x",   # type of x.amt
    "select max(amt)@ as amt from t where amt > 1 group by a",         # source column
    "select a -- order by f@",
    "select 'order by f@' from t",
]


@pytest.mark.parametrize("sql", NUMBER_AS_TEXT_OK)
def test_number_as_text_that_is_not_sorted_is_ignored(sql):
    assert find_numeric_text_order(["x = '''%s'''" % sql.replace("@", _CAST)]) == []


def test_number_sorted_as_text_is_reported_by_the_job(tmp_path):
    config = os.path.join(os.path.dirname(__file__), "fixtures", "python_corpus", "config")
    with open(os.path.join(config, "v2h.json"), encoding="utf-8") as f:
        rules = json.load(f)["sql-function"]
    ok, report, ctx = _run(tmp_path, {
        "s.py": "import os\nverticasql = '''select max(f::numeric(10,2)) from s.t'''\n"},
        sql_functions=rules)
    assert ok is True
    assert len(report) == 1
    line = int(report[0].split("s.py:")[1].split(":")[0])
    assert "Number sorted or compared as text (max): " in report[0]
    assert "max(f" + _CAST in _read(_out(ctx, "s.py")).splitlines()[line - 1]


def test_job_reports_mixed_types_of_known_columns(tmp_path):
    script = ("verticasql.append('''create table s.t (v varchar(9))''')\n"
              "verticasql.append('''select a from s.t where v = 1 and w = 2 and x = 3''')\n")
    ok, report, _ctx_ = _run(tmp_path, {"a.py": script}, column_datatype_map={"w": "text"})
    assert ok
    assert [line.split(": ", 1)[1] for line in report] == [
        "Types that the target does not mix: v = 1", "Types that the target does not mix: w = 2"]


@pytest.mark.parametrize("sql, found", [
    ("create temp table t (id int, s varchar(5)) on commit preserve rows", ["create temp table t"]),
    ("CREATE LOCAL TEMPORARY TABLE t%(D)s ON COMMIT PRESERVE ROWS AS select 'distributed by' a",
     ["CREATE LOCAL TEMPORARY TABLE t%(D)s"]),
    ("create temp table a (id int); create temp table b as select 1 distributed by (x)",
     ["create temp table a"]),
    ("create temp table t (id int) on commit preserve rows distributed by (id)", []),
    ("create temp table t as select 1 as id distributed randomly", []),
    ("create temp table t (like s.a including defaults)", []),
    ("create table t (id int)", []),
    ("select 1 -- create temp table t (id int)", []),
])
def test_temp_table_without_a_distribution_key(sql, found):
    assert [f.text for f in find_undistributed_temp_tables(["x = '''" + sql + "'''"])] == found


def test_job_reports_only_the_temp_table_that_lost_its_key(tmp_path):
    script = ("verticasql.append('''create local temporary table t1 (id int) on commit preserve rows "
              "segmented by hash(id) all nodes''')\n"
              "verticasql.append('''create local temporary table t2 on commit preserve rows as "
              "select id from s.t''')\n")
    ok, report, _ctx_ = _run(tmp_path, {"a.py": script})
    assert ok
    assert [line.split(": ", 1)[1] for line in report] == [
        "Temporary table without a distribution key: create local temporary table t2"]
