"""Forms reported from earlier migrations, converted with the shipped ``v2h.json``.

``tests/e2e_python_sql.py`` runs them on both databases; here every form also has cases
that must stay as they are.
"""

import pytest

from .test_conversion_rule_fixes import _RULES, _RULES_MODEL, _functions, _load, ctx  # noqa: F401
from vertica2synxdb.context import JobContext
from vertica2synxdb.sqlprocess import converter


def test_both_rule_files_are_the_same():
    assert _load(_RULES) == _load(_RULES_MODEL)


# On Vertica hh is the 24-hour clock, on the target the 12-hour clock.
@pytest.mark.parametrize("sql, expected", [
    ("to_timestamp(a,'yyyy-mm-dd hh:mi:ss')", "to_timestamp(a,'yyyy-mm-dd hh24:mi:ss')"),
    ("to_char(a, 'yyyymmddhhmiss' )", "to_char(a, 'yyyymmddhh24miss' )"),
    ("to_char(to_timestamp(a,'YYYY/MM/DD HH:MI'),'hh:mi')",
     "to_char(to_timestamp(a,'YYYY/MM/DD HH24:MI'),'hh24:mi')"),
    ("to_char(nvl(a,b), 'hh')", "to_char(nvl(a,b), 'hh24')"),
])
def test_hh_is_the_24_hour_clock(ctx, sql, expected):  # noqa: F811
    assert _functions("select " + sql, ctx) == "select " + expected


@pytest.mark.parametrize("sql", [
    "to_char(a,'yyyy-mm-dd hh24:mi')", "to_char(a,'hh12:mi')", "nvl(a,'hh')", "'yyyy hh:mi'"])
def test_other_hours_stay(ctx, sql):  # noqa: F811
    assert _functions("select " + sql, ctx) == "select " + sql


@pytest.mark.parametrize("sql, expected", [
    ("to_timestamp(a,'yyyy-mm-dd') + 1.25", "to_timestamp(a,'yyyy-mm-dd') + interval '1.25 day'"),
    ("to_timestamp(substr(a,1,10),'yyyy-mm-dd')-1",
     "to_timestamp(substr(a,1,10),'yyyy-mm-dd') - interval '1 day'"),
])
def test_days_added_to_any_to_timestamp(ctx, sql, expected):  # noqa: F811
    assert _functions("select " + sql, ctx) == "select " + expected


@pytest.mark.parametrize("sql, expected", [
    ("1,day(a)", "1,date_part('day', a)"),
    ("month(a)||year (a)", "date_part('month', a)||date_part('year', a)"),
    ("timestampadd(month,1,a)", "timestampadd('month',1,a)"),
    ("timestampadd(SS ,1,a)", "timestampadd('SS' ,1,a)"),
    ("timestampadd(mi,1,a)", "timestampadd('minute',1,a)"),
    ("timestampadd('month',1,a)", "timestampadd('month',1,a)"),
    ("to_date(a,'yyyymm')", "to_date(substr(a,1,6),'yyyymm')"),
    ("to_date(nvl(a, b), 'YYYYMM' )", "to_date(substr(nvl(a, b),1,6),'yyyymm')"),
    ("to_date(a,'yyyymmdd')", "to_date(a,'yyyymmdd')"),
    ("birthday(a), t.day, last_day(a)", "birthday(a), t.day, last_day(a)"),
])
def test_dates(ctx, sql, expected):  # noqa: F811
    assert _functions("select " + sql, ctx) == "select " + expected


# An integer has 64 bits on Vertica. The target cannot cast a boolean to bigint.
@pytest.mark.parametrize("sql, expected", [
    ("a::int", "a::bigint"),
    ("'5' :: INTEGER", "'5' ::bigint"),
    ("sum(case when a=1 then b::int end)::int", "sum(case when a=1 then b::bigint end)::bigint"),
    ("(a + b)::smallint", "(a + b)::bigint"),
    ("(case when a=1 then 1 end)::int", "(case when a=1 then 1 end)::bigint"),
    ("cast(nvl(a,'(') as integer)", "cast(nvl(a,'(') as bigint)"),
    ("cast(cast(a as integer) as varchar)", "cast(cast(a as bigint) as varchar)"),
    ("regexp_like(a, 'x')::int", "oracle.regexp_like(a, 'x')::int"),
    ("a::number", "a::numeric(38,0)"),
    ("cast(a as Number )", "cast(a as numeric(38,0) )"),
    ("a::number(20,2)", "a::numeric(20,2)"),
])
def test_casts(ctx, sql, expected):  # noqa: F811
    assert _functions("select " + sql, ctx) == "select " + expected


@pytest.mark.parametrize("sql", [
    "true::int", "(a=1)::int", "((a > 1) or b)::int", "(a is null)::int", "(not a)::int",
    "isutf8(a)::int", "cast(a in (1,2) as integer)", "1 and (a<>b)::int",
    "'a::int'", "1 -- a::int", "a::interval", "a::bigint", "a as integer_value", "b as number"])
def test_casts_that_stay(ctx, sql):  # noqa: F811
    assert _functions("select " + sql, ctx) == "select " + sql


@pytest.mark.parametrize("sql, expected", [
    ("a as 'endtime', b AS '名称' from t", 'a as "endtime", b as "名称" from t'),
    ("median(a) over(partition by b)",
     "vt_median((a)::numeric) filter (where (a) is not null) over(partition by b)"),
    ("median(nvl(a,0)) over ()",
     "vt_median((nvl(a,0))::numeric) filter (where (nvl(a,0)) is not null) over ()"),
    ("median(a) from t", "median(a) from t"),
    ("'known as ' || 'x' from t", "'known as ' || 'x' from t"),
    ("'a as ''b''' from t", "'a as ''b''' from t"),
    ("a from t where b like '%as ' and c='x'", "a from t where b like '%as ' and c='x'"),
])
def test_alias_and_median(ctx, sql, expected):  # noqa: F811
    assert _functions("select " + sql, ctx) == "select " + expected


@pytest.mark.parametrize("sql, expected", [
    ("select analyze_statistics('s.t')", "analyze s.t"),
    ("SELECT ANALYZE_STATISTICS( '%(schema)s.t_%(d)s' ) ", "analyze %(schema)s.t_%(d)s "),
    ("select analyze_statistics('s.t.c')", "select analyze_statistics('s.t.c')"),
    ("select analyze_statistics('s.t', 10)", "select analyze_statistics('s.t', 10)"),
])
def test_analyze_statistics(ctx, sql, expected):  # noqa: F811
    assert _functions(sql, ctx) == expected


@pytest.mark.parametrize("line, expected", [
    ("print(verticasql)", "print(hdsql)"),
    ("run(name, verticasql)", "run(name, hdsql)"),
    ("for q in verticasql:", "for q in hdsql:"),
    ("x = [verticasql][0]", "x = [hdsql][0]"),
    ("verticasql = []", "hdsql = []"),
    ("verticasql_check = []", "verticasql_check = []"),
])
def test_every_use_of_the_sql_variable_is_renamed(line, expected):
    c = JobContext()
    c.python_elements = _load(_RULES)["python-element"]
    assert converter.do_python_element_conversion("x.py", ["conn=gethdConn()", line], c)[1] == expected
