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
    # a number of days added to a timestamp cast, for any variable or column
    ("a>='%(ARG_OPTIME_HOUR)s'::timestamp-89", "a>='%(ARG_OPTIME_HOUR)s'::timestamp - interval '89 day'"),
    ("'%(ARG_OPTIME_ISO)s'::timestamp - 1 and b", "'%(ARG_OPTIME_ISO)s'::timestamp - interval '1 day' and b"),
    ("(a::timestamp-1, b::TIMESTAMP + 1.5)",
     "(a::timestamp - interval '1 day', b::TIMESTAMP + interval '1.5 day')"),
    # not a plain number of days
    ("a::timestamp - 2*b", "a::timestamp - 2*b"),
    ("a::timestamp - 1::int", "a::timestamp - 1::bigint"),
    ("a::timestamp - b::timestamp", "a::timestamp - b::timestamp"),
    ("a::timestamp --1 day", "a::timestamp --1 day"),
    ("a::datetime, b:: DATETIME(0)", "a::timestamp, b::timestamp(0)"),
    ("a::datetime-1", "a::timestamp - interval '1 day'"),
    ("a::datetime_x", "a::datetime_x"),
    ("hour(a), HOUR (b)", "date_part('hour', a), date_part('hour', b)"),
    ("rush_hour(a), s.hour(a), t.hour, hour", "rush_hour(a), s.hour(a), t.hour, hour"),
    ("datediff(hour, a, b)", "timestampdiff_ss('hour', a, b)"),
])
def test_function_rewrites(ctx, sql, expected):
    assert _functions(sql, ctx) == expected


# ``timestampdiff_ss`` (installed on the target) compares lower-case unit names and
# treats every other value as seconds, so the unit must come out normalised.
@pytest.mark.parametrize("function", ["datediff", "timestampdiff", "DATEDIFF"])
@pytest.mark.parametrize("unit,normal", [
    ("year", "year"), ("yy", "year"), ("yyyy", "year"),
    ("month", "month"), ("mm", "month"), ("m", "month"),
    ("day", "day"), ("dd", "day"), ("d", "day"), ("DAY", "day"),
    ("hour", "hour"), ("hh", "hour"),
    ("minute", "minute"), ("mi", "minute"), ("n", "minute"),
    ("second", "second"), ("ss", "second"), ("s", "second"),
])
def test_date_difference_unit_is_normalised(ctx, function, unit, normal):
    expected = "select timestampdiff_ss('%s', a, b)" % normal
    assert _functions("select %s(%s, a, b)" % (function, unit), ctx) == expected
    assert _functions("select %s( '%s', a, b)" % (function, unit), ctx) == expected


def _week(a, b):
    monday = "date_trunc('week', (%s)::timestamp + interval '1 day')::date"
    return "((%s - %s) / 7)" % (monday % b, monday % a)


# Vertica weeks start on Sunday; timestampdiff_ss counts full 7-day spans.
@pytest.mark.parametrize("sql,expected", [
    ("select timestampdiff('week', a, b)", "select " + _week(" a", " b")),
    ("select DATEDIFF(ww,nvl(a, f(b, 1)),b) + 1", "select " + _week("nvl(a, f(b, 1))", "b") + " + 1"),
])
def test_week_difference(ctx, sql, expected):
    assert _functions(sql, ctx) == expected


def test_week_number_counts_from_sunday(ctx):
    assert _functions("select week(nvl(a, b)), this_week(a)", ctx) == (
        "select floor((date_part('doy', (nvl(a, b))::timestamp) + date_part('dow', "
        "date_trunc('year', (nvl(a, b))::timestamp)) + 6) / 7), this_week(a)")


@pytest.mark.parametrize("sql,expected", [
    ("select a/b from t", "select a*1.0/b from t"),
    ("select sum(a) / sum(b) from t", "select sum(a)*1.0 / sum(b) from t"),
    ("select a/4*100", "select a*1.0/4*100"),
    ("select %(N)s/b", "select %(N)s*1.0/b"),
    ("select 'x', a/b, 'y/z'", "select 'x', a*1.0/b, 'y/z'"),
])
def test_integer_division_keeps_the_fraction(ctx, sql, expected):
    assert _functions(sql, ctx) == expected


@pytest.mark.parametrize("sql", [
    "select a/2.5", "select 'a/b' || c", "select to_char(a, 'yyyy/mm/dd')",
    "select /*+direct*/ a", "select a /* b */ from t"])
def test_not_an_integer_division(ctx, sql):
    assert _functions(sql, ctx) == sql


@pytest.mark.parametrize("char", list(r"\.^$|?*+()[]{}"))
def test_single_regex_character_is_not_taken_literally(ctx, char):
    assert _functions("select regexp_replace(a, '%s', 'x')" % char, ctx) == (
        "select pg_catalog.regexp_replace(a, '%s', 'x', 'g')" % char)


def test_single_plain_character_still_uses_replace(ctx):
    assert _functions("select regexp_replace(a, ',', 'x')", ctx) == (
        "select pg_catalog.replace(a, ',', 'x')")


_NATIVE = "pg_catalog.regexp_replace(%s, 'g')"


@pytest.mark.parametrize("call, expected", [
    ("regexp_replace(t,'-','')", "pg_catalog.replace(t, '-', '')"),
    ("regexp_replace(t,'-| ','')", _NATIVE % "t, '-| ', ''"),
    ("REGEXP_REPLACE ( a.t , '-| ' ,'' )", _NATIVE % "a.t, '-| ', ''"),
    ("regexp_replace(substr(ts,1,10),'-','')", "pg_catalog.replace(substr(ts,1,10), '-', '')"),
    ("regexp_replace(nvl(t,'(,'), '[0-9]+', ')')", _NATIVE % "nvl(t,'(,'), '[0-9]+', ')'"),
    ("substr(regexp_replace(ts,'-| |:',''),1,8)",
     "substr(" + _NATIVE % "ts, '-| |:', ''" + ",1,8)"),
    ("regexp_replace(regexp_replace(ts,'-',''),'a|b','')",
     _NATIVE % "pg_catalog.replace(ts, '-', ''), 'a|b', ''"),
    ("regexp_replace(a||'it''s','x+',b)", _NATIVE % "a||'it''s', 'x+', b"),
    ("regexp_replace(trim(t),'a+')", _NATIVE % "trim(t), 'a+', ''"),
    ("regexp_replace(t, p, 'x')", _NATIVE % "t, p, 'x'"),
    # A backslash in the replacement has a meaning only in regexp_replace.
    ("regexp_replace(trim(t),'x','\\\\')", _NATIVE % "trim(t), 'x', '\\\\'"),
    # The defaults, written out.
    ("regexp_replace(t,'-','',1)", "pg_catalog.replace(t, '-', '')"),
    ("regexp_replace(t,'a+','',1,0)", _NATIVE % "t, 'a+', ''"),
])
def test_regexp_replace_becomes_native(ctx, call, expected):
    assert _functions("select %s from x" % call, ctx) == "select %s from x" % expected


@pytest.mark.parametrize("pattern, expected", [
    ("^(0*+)", "^(0*)"), ("a++", "a+"), ("a?+$", "a?$"), ("[0-9]{2}+", "[0-9]{2}"),
    ("[+*]+", "[+*]+"),            # not possessive: the first + is in brackets
    (r"a\*+", r"a\*+"),            # one or more *
])
def test_possessive_quantifier_at_the_end_is_plain(ctx, pattern, expected):
    assert _functions("select regexp_replace(t,'%s','')" % pattern, ctx) == (
        "select " + _NATIVE % ("t, '%s', ''" % expected))


@pytest.mark.parametrize("call", [
    "regexp_replace(t,'a+','',3)",          # start position
    "regexp_replace(t,'a+','',1,2)",        # one occurrence only
    "regexp_replace(t,'a+','',1,0,'i')",    # modifiers
    "regexp_replace(t,'a*+a','')",          # possessive: a plain quantifier would match more
    "regexp_replace(t,'a+' /* it's */,'')",
    "regexp_replace(t,'a+',''",             # parentheses do not match
])
def test_regexp_replace_without_a_native_form_is_left_alone(ctx, call):
    assert _functions("select " + call, ctx) == "select oracle." + call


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


def _native(sql, ctx):
    return " ".join(converter.do_native_conversion([sql], ctx)[0].replace(";", " ").split()).replace("( ", "(")


@pytest.mark.parametrize("tail,distribution", [
    ("segmented by hash(a) all nodes", " DISTRIBUTED BY (a)"),
    ("ORDER BY a, b SEGMENTED BY HASH(t1.a, t1.b) ALL NODES KSAFE 1", " DISTRIBUTED BY (a, b)"),
    ("order by a", ""), ("unsegmented all nodes", ""), ("order by a unsegmented all nodes ksafe", ""),
])
def test_ordinary_table_segmentation(ctx, tail, distribution):
    out = _native("create table s.t1 (a int, b int) " + tail, ctx)
    assert out.replace("(a, b)", "(a,b)") == (
        "create table s.t1 (a bigint, b bigint) %s%s" % (_CLAUSES, distribution)
    ).replace("(a, b)", "(a,b)")


_RANKED = "select a, row_number() over(partition by b order by a) rn from s.t"


@pytest.mark.parametrize("create", ["create table s.t1", "create local temporary table t1"])
@pytest.mark.parametrize("tail,converted", [
    ("", ""), (" order by a", " order by a"),
    (" segmented by hash(a) all nodes", " DISTRIBUTED BY (a)"),
    (" order by a segmented by hash(a) all nodes", " DISTRIBUTED BY (a)"),
    (" order by a unsegmented all nodes", ""),
])
def test_as_query_keeps_the_order_of_its_window_functions(ctx, create, tail, converted):
    assert _native("%s as %s%s" % (create, _RANKED, tail), ctx).lower() == (
        "%s %s as %s%s" % (create, _CLAUSES, _RANKED, converted)).lower()


@pytest.mark.parametrize("rows", ["PRESERVE", "DELETE"])
@pytest.mark.parametrize("tail", ["", " order by a", " unsegmented all nodes"])
def test_temp_table_with_on_commit(ctx, rows, tail):
    out = _native("create local temporary table t1 (a int) on commit %s rows%s" % (
        rows.lower(), tail), ctx)
    assert out == ("create local temporary table t1 (a bigint) with (appendonly=true) "
                   "ON COMMIT %s ROWS tablespace ts1" % rows)


def test_partition_column_without_parentheses(ctx):
    ctx.partition_rule = _load(_RULES)["partition-rule"]
    header = "create table s.t1 (a int, statis_date varchar(8)) partition by "
    assert _native(header + "statis_date", ctx) == _native(header + "(statis_date)", ctx)
    assert "PARTITION BY LIST (statis_date)" in _native(header + "statis_date", ctx)
