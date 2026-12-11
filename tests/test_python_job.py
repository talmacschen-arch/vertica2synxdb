"""Synthetic end-to-end tests for ApplicationPythonMigrationJob (M9b).

These drive the real job over tiny hand-authored scripts (no customer data), so
they run in CI. They assert the job's own behaviours — embedded-SQL block
extraction, python-element/connection rewrite, include-python filtering, the
subdirectory relative-path mirroring, the ``tablename`` subtype, and the
manual-python passthrough — plus regressions for the two faithful-port fixes M9b
needed (create-table-stmt recording and the single-trailing-newline in
``do_null_processing``).

The full fidelity check against the real customer ``python_script/**/*.expect``
corpus is run locally against the on-box Java fixtures (that corpus and its
config are customer-sensitive and are not committed to this public repo).
"""

import os

from vertica2synxdb.context import JobContext
from vertica2synxdb.sqlprocess import converter
from vertica2synxdb.sqlprocess.converter import do_parse
from vertica2synxdb.migrate.application.python.application_python_migration_job import (
    ApplicationPythonMigrationJob,
)


def _elements():
    return {
        "import-name": [
            {"from": " vPythonFunctions ", "to": " hdPythonFunctions ", "match-type": "string"},
        ],
        "variable-name": [
            {"from": "verticasql", "to": "hdsql", "match-type": "string"},
        ],
        "DSN-name": [
            {"from": "'(?i)VerticaDM'", "to": "'HashDataCloudVersion'", "match-type": "regex"},
        ],
        "python-function": [
            {"from": "vQueryExe", "to": "hdQueryExe", "match-type": "string"},
            {"from": "VerticaExe", "to": "hdExe", "match-type": "string"},
        ],
    }


def _ctx(base, **over):
    c = JobContext()
    c.folder_root = str(base)
    c.folder_subdir = "."
    c.extra_leaf_sub_dir = ""
    c.input_folder_python = "in"
    c.output_folder_python = "out"
    c.python_elements = _elements()
    for k, v in over.items():
        setattr(c, k, v)
    return c


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _in(base, rel):
    return os.path.join(str(base), "in", rel)


def _out(ctx, rel):
    return os.path.join(ctx.get_output_folder_python(), rel)


# --- connection normalisation + element renames -------------------------------

def test_job_rewrites_connection_and_elements(tmp_path):
    _write(_in(tmp_path, "s.py"), "\n".join([
        "from  vPythonFunctions  import *",
        'taskPosition=""',
        "try:",
        "    verticaRP='VerticaDM'",
        "    query=vQueryExe(verticasql,name,verticaRP,dates,taskPosition)",
    ]) + "\n")
    ctx = _ctx(tmp_path)
    assert ApplicationPythonMigrationJob().do_it(ctx) is True

    out = _read(_out(ctx, "s.py")).splitlines()
    assert out == [
        "from  hdPythonFunctions  import *",
        'taskPosition=""',
        'conn=""',
        "try:",
        "    hdRP='HashDataCloudVersion'",
        "    conn=gethdConn(name,hdRP,conn,dates,taskPosition)",
        "    query=hdQueryExe(hdsql,name,conn,dates,taskPosition)",
    ]


# --- embedded SQL block extraction + reassembly -------------------------------

def test_job_extracts_and_reassembles_sql_block(tmp_path):
    # single-line verticasql.append('''<sql>''' % vars()) — the quotes and the
    # surrounding python must be preserved; the variable name is renamed.
    _write(_in(tmp_path, "s.py"),
           "verticasql.append('''select 1 from csap.t''' % vars())\n")
    ctx = _ctx(tmp_path)
    assert ApplicationPythonMigrationJob().do_it(ctx) is True

    line = _read(_out(ctx, "s.py")).rstrip("\n")
    assert line.startswith("hdsql.append('''")      # variable renamed, open quote kept
    assert "select 1 from csap.t" in line            # SQL extracted + reinserted
    assert line.endswith("''' % vars())")            # close quote + python tail kept


def test_job_extracts_multiline_sql_block(tmp_path):
    _write(_in(tmp_path, "s.py"), "\n".join([
        "verticasql.append('''",
        "   select a from csap.t",
        "   where x = 1",
        "''' % vars())",
    ]) + "\n")
    ctx = _ctx(tmp_path)
    assert ApplicationPythonMigrationJob().do_it(ctx) is True
    body = _read(_out(ctx, "s.py"))
    assert "hdsql.append('''" in body
    assert "select a from csap.t" in body
    assert "where x = 1" in body
    assert "''' % vars())" in body


# --- include-python restricts to one script -----------------------------------

def test_job_include_python_filters_one(tmp_path):
    _write(_in(tmp_path, "keep.py"), "x=1\n")
    _write(_in(tmp_path, "skip.py"), "y=2\n")
    ctx = _ctx(tmp_path, include_python="keep")
    assert ApplicationPythonMigrationJob().do_it(ctx) is True
    assert os.path.exists(_out(ctx, "keep.py"))
    assert not os.path.exists(_out(ctx, "skip.py"))


# --- subdirectory relative path is mirrored -----------------------------------

def test_job_mirrors_subdir_relative_path(tmp_path):
    _write(_in(tmp_path, "d1/d2/deep.py"), "z=3\n")
    ctx = _ctx(tmp_path, include_python="deep")
    assert ApplicationPythonMigrationJob().do_it(ctx) is True
    assert os.path.exists(_out(ctx, "d1/d2/deep.py"))


# --- tablename subtype: source tables read but not created --------------------

def test_job_tablename_subtype_lists_unmade_source_tables(tmp_path):
    _write(_in(tmp_path, "s.py"), "\n".join([
        "verticasql.append('''",
        "   create local temporary table sch.tmp_t ( c int ) ;",
        "   insert into sch.tmp_t select 1 from csap.src_a ;",
        "   select 1 from csap.src_b join csap.src_a on 1=1 ;",
        "''' % vars())",
    ]) + "\n")
    ctx = _ctx(tmp_path, include_python="s", job_sub_type="tablename")
    assert ApplicationPythonMigrationJob().do_it(ctx) is True

    listed = _read(_out(ctx, "s.py.tablename.list")).splitlines()
    # created table (sch.tmp_t) excluded; the two source tables, sorted, remain
    assert listed == ["csap.src_a", "csap.src_b"]


# --- manual-python dir: file used verbatim ------------------------------------

def test_job_manual_dir_used_verbatim(tmp_path):
    _write(_in(tmp_path, "m.py"), "original = 1\n")
    manual_dir = str(tmp_path / "manual")
    _write(os.path.join(manual_dir, "m.py"), "hand_edited = 2\nverticasql = 3\n")
    ctx = _ctx(tmp_path, include_python="m", manual_python_dir=manual_dir)
    assert ApplicationPythonMigrationJob().do_it(ctx) is True
    # schema-map off -> the manual file is copied through untouched (no renames)
    assert _read(_out(ctx, "m.py")) == "hand_edited = 2\nverticasql = 3\n"


# --- regressions for the two faithful-port fixes M9b needed -------------------

def test_do_null_processing_keeps_single_trailing_newline():
    # Java String.split("\n") drops the trailing empty; the port must too, else the
    # "+= \n" re-add doubles the newline (would inject a blank line in the corpus).
    ctx = JobContext()
    ctx.column_datatype_map = {"ignored": "int"}  # non-empty so the body runs
    assert converter.do_null_processing(["foo ;\n"], ctx) == ["foo ;\n"]
    assert converter.do_null_processing(["a\nb\n"], ctx) == ["a\nb\n"]


def test_create_table_parse_records_stmt_for_datatype_lookup():
    # CreateTableDDL.parse must record the raw stmt (Java CreateTableDDL.java:102)
    # so doFunctionConversion's check-column-datatype cast rewrite can find a
    # column's declared type. Without it, 0::<type> casts never resolve.
    ctx = JobContext()
    ctx.reset_all_create_table_stmts()
    stmt = "CREATE TABLE sch.t (is_num int, nm varchar(10))"
    do_parse(stmt, ctx)
    assert stmt in ctx.get_all_create_table_stmts()
