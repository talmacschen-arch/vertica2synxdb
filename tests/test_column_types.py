"""What depends on the type of a column: ``null as x``, CREATE TABLE ... LIKE, mixed types."""

import pytest

from .test_conversion_rule_fixes import _functions, ctx  # noqa: F401
from vertica2synxdb.sqlprocess import converter
from vertica2synxdb.migrate.application.python.conversion_check import (
    find_mixed_types, find_vertica_leftovers)


@pytest.mark.parametrize("sql", [
    "insert into t select 1, null as n, a from u where b=1",
    "insert into t (a,b) with q as (select 1 x from u) select x, null as n from q",
    "insert into t select a, null as n, sum(b) from u group by a",
    "select a, null as n from u union all select a, f(b,c) from u",
    "select f(a,b), null as n from u union select 1, null as n union select 1, 2 from u",
    "create table x as select null as n union all select 5",
    "select * from (select null as n union all select b from u) q",
    "select a is null as n, a is  not null as m from u",
    "select cast(null as varchar), 'null as x' from u -- null as y",
])
def test_null_without_a_type(ctx, sql):  # noqa: F811
    assert _functions(sql, ctx) == sql


@pytest.mark.parametrize("sql", [
    "create table x as select 1 a, null as n from u",
    "select a from (select null as n from u) q",
    "insert into t select n from (select null as n from u) q",
    "insert into t select distinct a, null as n from u",
    "insert into t select a, null as n from u group by 1, 2",
    "insert into t select a, null as n from u group by a, n",
    "insert into t select null as n union all select null",
    "insert into t select *, null as n from u union all select *, 1 from u",
    "select 1; select null as n from u",
    " null as n, ",
])
def test_null_gets_varchar(ctx, sql):  # noqa: F811
    assert _functions(sql, ctx) == sql.replace("null as n", "null::varchar as n")


@pytest.mark.parametrize("sql, expected", [
    ("create table s.b like s.a", "create table s.b (like s.a including defaults including storage)"),
    ("CREATE TABLE IF NOT EXISTS b%(D)s LIKE a INCLUDING PROJECTIONS ;",
     "CREATE TABLE IF NOT EXISTS b%(D)s (like a including defaults including storage)"),
])
def test_create_table_like(ctx, sql, expected):  # noqa: F811
    ctx.tablespace_name = None
    converted = converter.do_native_conversion([sql], ctx)[0]
    assert " ".join(_functions(converted, ctx).split()) == expected + " ;"
    assert find_vertica_leftovers(["x = '''", converted, "'''"]) == []


def test_like_in_the_query_of_a_new_table(ctx):  # noqa: F811
    converted = converter.do_native_conversion(
        ["create table b as select a from t where a like 'x'"], ctx)[0]
    assert "with (appendonly=true)" in converted and converted.count("like") == 1


def test_other_create_table_like_is_reported():
    sql = "create local temp table b like a on commit preserve rows"
    assert len(find_vertica_leftovers(["x = '''" + sql + "'''"])) == 1


_TABLE = ("a = '''create temp table t (id int, n numeric(9,2), v varchar(9) default 'a,b', "
          "w char(2), tm timestamp not null, d date, constraint c unique (id))'''")


def _mixed(sql, datatypes=None, table=_TABLE):
    return [f.text for f in find_mixed_types([table, "b = '''" + sql + "'''"], datatypes)]


@pytest.mark.parametrize("sql, found", [
    ("select v * 2, 1 + v from t", ["v * 2", "1 + v"]),
    ("select 1 from t a where a.v = 12 and id<>a.v", ["a.v = 12", "id<>a.v"]),
    ("select 1 from t where v in (1,2) or v between 1 and 2", ["v in (1", "v between 1"]),
    ("select 1 from t a join t b on a.d = b.v", ["a.d = b.v"]),
    ("select id || n, id || rank() over(order by id) from t", ["id || n", "id || rank("]),
    ("select tm + 1, tm - n from t", ["tm + 1", "tm - n"]),
    ("select 1 from t where id<3 and (case when v='x' then 1 else 0 end)",
     ["case when v='x' then 1 else 0 end"]),
    ("update t set v = 5 where v = 6", ["v = 6"]),
])
def test_mixed_types_are_reported(sql, found):
    assert _mixed(sql) == found


@pytest.mark.parametrize("sql", [
    "select v || id, id + n, d + 1, tm - tm, id * 2 from t where v = '12' and tm > d and v = w",
    "select v::int = 12, 12 = v::int, 'v = 12', f(v) = 1, tm + interval '1 day' from t -- v = 1",
    "select 1 from t where (case when v='x' then 1 else 0 end) = 1 and v in ('1','2')",
    "select 1 from t where unknown = 12 and v = %(DAY)s and tm >= '2026-01-01'",
    "insert into t (id, v) values (1, 2)",
])
def test_types_that_fit_are_not_reported(sql):
    assert _mixed(sql) == []


def test_types_from_the_column_file():
    assert _mixed("select 1 from t where v = 1", {"V": "varchar"}, "") == ["v = 1"]
    # the script's own table is closer
    assert _mixed("select 1 from t where v = 1", {"v": "int8"}) == ["v = 1"]
    # two tables with different types: unknown
    assert _mixed("select 1 from t where v = 1", {}, _TABLE + "\nc = '''create table u (v int)'''") == []
