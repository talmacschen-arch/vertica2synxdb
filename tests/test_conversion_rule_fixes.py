"""Rewrites the Java tool got wrong, checked with the shipped ``v2h.json`` rules.

The original rules turned valid Vertica SQL into SQL the target rejects, and some
``.expect`` files recorded the broken output. These tests load the real rule file
(not a copy), so they fail if the rules regress.
"""

import json
import os

import pytest

from vertica2synxdb.context import JobContext
from vertica2synxdb.sqlprocess import converter

_FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
_RULES = os.path.join(_FX, "python_corpus", "config", "v2h.json")
_RULES_MODEL = os.path.join(_FX, "java_e2e", "config", "v2h.json")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def ctx():
    rules = _load(_RULES)
    c = JobContext()
    c.sql_functions = rules["sql-function"]
    c.datatype = rules["datatype-map"]
    c.datatype_v2 = rules["datatype-map-v2"]
    c.do_add_collate_c = True
    c.compression_clause = "with (appendonly=true)"
    c.tablespace_name = "ts1"
    return c


def _functions(sql, ctx):
    return converter.do_function_conversion("x.py", [sql], ctx)[0]


def test_both_shipped_rule_files_are_identical():
    assert _load(_RULES) == _load(_RULES_MODEL)


@pytest.mark.parametrize("sql,expected", [
    ("select getdate()", "select now()"),
    ("select GETDATE ( )", "select now()"),
    ("select getdate() - 1", "select  now() - interval '1 day' "),
    ("select zeroifnull(a)", "select coalesce(a, 0)"),
    ("select ZEROIFNULL(sum(nvl(a, 1)))", "select coalesce(sum(nvl(a, 1)), 0)"),
    ("select zeroifnull(a), zeroifnull(b)", "select coalesce(a, 0), coalesce(b, 0)"),
    ("select ifnull(a, 1), isnull(b, 2)", "select coalesce(a, 1), coalesce(b, 2)"),
    ("select t.c from t where(ifnull(a, 1))=1", "select t.c from t where(coalesce(a, 1))=1"),
])
def test_function_rewrites(ctx, sql, expected):
    assert _functions(sql, ctx) == expected


# ``timestampdiff_ss`` (installed on the target) compares lower-case unit names and
# treats every other value as seconds, so the unit must come out normalised.
@pytest.mark.parametrize("function", ["datediff", "timestampdiff", "DATEDIFF"])
@pytest.mark.parametrize("unit,normal", [
    ("year", "year"), ("yy", "year"), ("yyyy", "year"),
    ("month", "month"), ("mm", "month"), ("m", "month"),
    ("week", "week"), ("ww", "week"), ("wk", "week"),
    ("day", "day"), ("dd", "day"), ("d", "day"), ("DAY", "day"),
    ("hour", "hour"), ("hh", "hour"),
    ("minute", "minute"), ("mi", "minute"), ("n", "minute"),
    ("second", "second"), ("ss", "second"), ("s", "second"),
])
def test_date_difference_unit_is_normalised(ctx, function, unit, normal):
    expected = "select timestampdiff_ss('%s', a, b)" % normal
    assert _functions("select %s(%s, a, b)" % (function, unit), ctx) == expected
    assert _functions("select %s( '%s', a, b)" % (function, unit), ctx) == expected


@pytest.mark.parametrize("sql", [
    "select datediff('quarter', a, b)",       # would silently be counted in seconds
    "select timestampdiff(microsecond, a, b)",
])
def test_unsupported_date_difference_unit_is_left_alone(ctx, sql):
    assert _functions(sql, ctx) == sql


@pytest.mark.parametrize("declared,expected", [
    ("varchar (60)", 'varchar (60) collate "C"'),
    ("char (6)", 'char (6) collate "C"'),
    ("varchar(60)", 'varchar(60) collate "C"'),
    ("varchar", 'varchar collate "C"'),
    ("char", 'char collate "C"'),
])
def test_collate_added_once_after_the_length(ctx, declared, expected):
    out = converter.do_datatype_conversion_v2(["create table t (a %s, b int)" % declared], ctx)[0]
    assert " ".join(out.split()).replace(" ,", ",") == "create table t (a %s, b int)" % expected


def test_temp_table_as_select_with_on_commit_has_each_clause_once(ctx):
    out = converter.do_native_conversion([
        "create local temporary table t1 on commit preserve rows as select a from s.t "
        "order by a segmented by hash(a) all nodes"], ctx)[0]
    assert " ".join(out.split()) == (
        "create local temporary table t1 with (appendonly=true) ON COMMIT PRESERVE ROWS "
        "tablespace ts1 as select a from s.t DISTRIBUTED BY (a)")


def test_temp_table_as_select_without_on_commit_still_gets_the_clauses(ctx):
    out = converter.do_native_conversion([
        "create local temporary table t1 as select a from s.t segmented by hash(a) all nodes"],
        ctx)[0]
    assert " ".join(out.split()) == (
        "create local temporary table t1 with (appendonly=true) tablespace ts1 "
        "as select a from s.t DISTRIBUTED BY (a)")


@pytest.mark.parametrize("as_select", ["as select", "AS SELECT", "As\n  Select"])
@pytest.mark.parametrize("create,target", [
    ("create table s.t1", "create table s.t1"),
    ("CREATE LOCAL TEMPORARY TABLE t1", "CREATE LOCAL TEMPORARY TABLE t1"),
])
def test_as_select_keeps_clauses_ahead_of_the_query_in_any_case(ctx, create, target, as_select):
    out = converter.do_native_conversion(["%s %s a from s.t" % (create, as_select)], ctx)[0]
    assert " ".join(out.replace(";", "").split()) == (
        target + " with (appendonly=true) tablespace ts1 as select a from s.t")


def test_upper_case_temp_table_as_select_with_on_commit_has_each_clause_once(ctx):
    out = converter.do_native_conversion([
        "CREATE LOCAL TEMPORARY TABLE t1 ON COMMIT PRESERVE ROWS AS SELECT a FROM s.t"], ctx)[0]
    assert " ".join(out.split()) == (
        "CREATE LOCAL TEMPORARY TABLE t1 with (appendonly=true) ON COMMIT PRESERVE ROWS "
        "tablespace ts1 AS SELECT a FROM s.t")


_CLAUSES = "with (appendonly=true) tablespace ts1"


@pytest.mark.parametrize("query", [
    "AS (SELECT a FROM s.t)",
    "as(select a from s.t)",
    "AS ((SELECT a FROM s.t) UNION (SELECT a FROM s.u))",
    "AS WITH x AS (SELECT 1 a) SELECT a FROM x",
    "AS /*+direct*/ SELECT a FROM s.t",
    "AS /*+ direct, label(x) */ (SELECT a FROM s.t)",
    "AS -- note\nSELECT a FROM s.t",
])
@pytest.mark.parametrize("header", [
    "CREATE TABLE s.t1",
    "CREATE TABLE IF NOT EXISTS s.t1",
    "CREATE TABLE s.t1 (a, b)",
    "CREATE TABLE s.t_%(ARG_OPTIME)s",
    "CREATE LOCAL TEMPORARY TABLE t1",
])
def test_clauses_go_ahead_of_every_form_of_as_query(ctx, header, query):
    out = converter.do_native_conversion(["%s %s" % (header, query)], ctx)[0]
    assert " ".join(out.replace(";", "").split()) == (
        "%s %s %s" % (header, _CLAUSES, " ".join(query.split())))


@pytest.mark.parametrize("query", [
    "AS (SELECT a FROM s.t)", "AS WITH x AS (SELECT 1 a) SELECT a FROM x",
    "AS /*+direct*/ SELECT a FROM s.t"])
def test_as_query_with_on_commit_or_distribution_has_each_clause_once(ctx, query):
    out = converter.do_native_conversion([
        "CREATE LOCAL TEMPORARY TABLE t1 ON COMMIT PRESERVE ROWS " + query], ctx)[0]
    assert " ".join(out.split()) == (
        "CREATE LOCAL TEMPORARY TABLE t1 with (appendonly=true) ON COMMIT PRESERVE ROWS "
        "tablespace ts1 " + query)
    out = converter.do_native_conversion([
        "CREATE LOCAL TEMPORARY TABLE t1 %s SEGMENTED BY hash(a) ALL NODES" % query], ctx)[0]
    assert " ".join(out.split()) == (
        "CREATE LOCAL TEMPORARY TABLE t1 %s %s DISTRIBUTED BY (a)" % (_CLAUSES, query))


def test_cte_after_a_plain_create_table_does_not_attract_the_clauses(ctx):
    # One python SQL block may hold several statements.
    out = converter.do_native_conversion([
        "create local temporary table t1 (a int) segmented by hash(a) all nodes;\n"
        "insert into t1 with x as (select 1 a) select a from x"], ctx)[0]
    assert " ".join(out.split()) == (
        "create local temporary table t1 (a bigint) %s DISTRIBUTED BY (a); "
        "insert into t1 with x as (select 1 a) select a from x" % _CLAUSES)
