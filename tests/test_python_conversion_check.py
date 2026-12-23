"""The python job must not silently pass over SQL it did not convert."""

import os

import pytest

from .test_python_job import _ctx, _in, _out, _read, _write
from vertica2synxdb.migrate.application.python.application_python_migration_job import (
    ApplicationPythonMigrationJob,
)
from vertica2synxdb.migrate.application.python.conversion_check import (
    find_unconverted_sql,
    find_vertica_leftovers,
)

_SQL = "select a from s.t where b = 1"


def _run(tmp_path, scripts):
    """Convert ``{name: text}``; returns (job result, report lines, ctx)."""
    for name, text in scripts.items():
        _write(_in(tmp_path, name), text)
    ctx = _ctx(tmp_path)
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
