"""Rewrites that depend on the structure of the statement (``sqlprocess/structural.py``).

``tests/e2e_python_sql.py`` runs them on both databases.
"""

import pytest

from .test_conversion_rule_fixes import _functions, ctx  # noqa: F401
from vertica2synxdb.migrate.application.python.conversion_check import find_vertica_leftovers


@pytest.mark.parametrize("sql, expected", [
    ("select max(a='1'), min(b > 1) from t", "select bool_or(a='1'), bool_and(b > 1) from t"),
    ("select MAX ( a is null ) over(partition by b) from t",
     "select bool_or( a is null ) over(partition by b) from t"),
    ("select max(max(a in ('x','y'))) from t", "select max(bool_or(a in ('x','y'))) from t"),
    ("select max(case when a=1 then 2 end), max(a), max('a=b'), t.max(a=1) from t", None),
    ("select max(nvl(a, 1)) = 2 from t", None),
])
def test_max_and_min_of_a_boolean(ctx, sql, expected):  # noqa: F811
    assert _functions(sql, ctx) == (expected or sql)


@pytest.mark.parametrize("sql, expected", [
    ("select a,grouping_id() from t group by rollup(a, f(b,c))",
     "select a,grouping(a, f(b,c)) from t group by rollup(a, f(b,c))"),
    ("select GROUPING_ID( ) from t where a=1 group by d,grouping sets((a,b),(a),()) having count(*)>1 "
     "order by GROUPING_ID()",
     "select grouping(d, a, b) from t where a=1 group by d,grouping sets((a,b),(a),()) having count(*)>1 "
     "order by grouping(d, a, b)"),
    ("select x from (select grouping_id() x from t group by cube(a)) q group by x",
     "select x from (select grouping(a) x from t group by cube(a)) q group by x"),
    ("select GROUPING_ID(a) from t group by a", "select grouping(a) from t group by a"),
    # a column number is not an argument of grouping()
    ("select a,grouping() from t group by rollup(1)", None),
    ("select grouping() from t", None),
])
def test_grouping_id_without_arguments(ctx, sql, expected):  # noqa: F811
    assert _functions(sql, ctx) == (expected or sql)


@pytest.mark.parametrize("sql, expected", [
    ("select 'all' p,g from t group by 'all', g order by g",
     "select 'all' p,g from t group by 'all'::varchar, g order by g"),
    ("select 'a' from t group by rollup(g,'a')", "select 'a' from t group by rollup(g,'a'::varchar)"),
    ("select 1 from t group by 1, a||'x'", None),
    ("select 'group by ''a''' from t", None),
])
def test_group_by_a_constant(ctx, sql, expected):  # noqa: F811
    assert _functions(sql, ctx) == (expected or sql)


_CALL = "strcat(s using parameters separator=';') over (partition by %s order by d asc)"
_AGG = "string_agg(s, ';' order by d asc)"


@pytest.mark.parametrize("sql, expected", [
    ("select id, " + _CALL % "id" + " as f from t where id in (1,2)",
     "select id, " + _AGG + " as f from t where id in (1,2) group by id"),
    ("insert into x select a.id, " + _CALL % "a.id, f(b,c)" + "\nfrom a join b on a.i=b.i -- why\n;",
     "insert into x select a.id, " + _AGG + "\nfrom a join b on a.i=b.i group by a.id, f(b,c) -- why\n;"),
    ("select * from (select " + _CALL % "id" + " f from t) q union all select 'x'",
     "select * from (select " + _AGG + " f from t group by id) q union all select 'x'"),
    ("select id, strcat(s) over(partition by id) f from t where a in (1) order by 1 limit 3",
     "select id, string_agg(s, ', ') f from t where a in (1) group by id order by 1 limit 3"),
    ("select " + _CALL % "id" + " from t union select b from u",
     "select " + _AGG + " from t group by id union select b from u"),
    # a constant is not a column number
    ("select " + _CALL % "1" + " from t", "select " + _AGG + " from t"),
    ("select " + _CALL % "'x', b" + " from t", "select " + _AGG + " from t group by b"),
    # already grouped; and a fragment of a statement
    ("select " + _CALL % "id" + " from t group by id", "select " + _AGG + " from t group by id"),
    (_CALL % "id" + " as f", _AGG + " as f"),
])
def test_strcat_gets_its_group_by(ctx, sql, expected):  # noqa: F811
    assert _functions(sql, ctx) == expected


@pytest.mark.parametrize("sql, expected", [
    ("select id, strsplit(t.s) over(partition by id) from t",
     "select id,  unnest(string_to_array(t.s, ',')) as s from t"),
    ("select strsplit(s using parameters separator=';') over(partition by id), id from t",
     "select  unnest(string_to_array(s, ';')) as s , id from t"),
    ("select id, strsplit(s) over(partition by id) k from t",
     "select id,  unnest(string_to_array(s, ',')) k from t"),
    ("select id, strsplit(s) over(partition by id) as k from t",
     "select id,  unnest(string_to_array(s, ',')) as k from t"),
])
def test_strsplit_keeps_the_column_name(ctx, sql, expected):  # noqa: F811
    assert " ".join(_functions(sql, ctx).split()) == " ".join(expected.split())


@pytest.mark.parametrize("sql, expected", [
    ("select (to_timestamp(case when a=1 then b end,'yyyymmdd')-c::timestamp) second w",
     "select extract(epoch from (to_timestamp(case when a=1 then b end,'yyyymmdd')-c::timestamp)) w"),
    ("select (a-b) second from t", None),               # may be an alias
    ("select f(a::timestamp-b) second from t", None),
])
def test_difference_in_seconds(ctx, sql, expected):  # noqa: F811
    assert _functions(sql, ctx) == (expected or sql)


_MERGE = ("MERGE /*+direct*/ INTO s.t t1 USING (select id, b from u where c='when matched') t2\n"
          "ON (t1.id=t2.id)\n")
_UPDATE = "WHEN MATCHED THEN UPDATE SET t1.n = t1.n+f(t2.b,1), m='a,b' "
_INSERT = "WHEN NOT MATCHED THEN INSERT (t1.id,n) VALUES (t2.id, nvl(t2.b,0))"
_NEW_UPDATE = ("update s.t t1\nset n = t1.n+f(t2.b,1), m = 'a,b'\n"
               "from (select id, b from u where c='when matched') t2\nwhere (t1.id=t2.id)")
_NEW_INSERT = ("insert into s.t (id, n)\nselect t2.id, nvl(t2.b,0)\n"
               "from (select id, b from u where c='when matched') t2\n"
               "where not exists (select 1 from s.t t1\nwhere (t1.id=t2.id)\n)")


@pytest.mark.parametrize("sql, expected", [
    (_MERGE + _UPDATE + _INSERT, _NEW_UPDATE + ";\n" + _NEW_INSERT),
    (_MERGE + _INSERT + "\n" + _UPDATE + ";\n", _NEW_UPDATE + ";\n" + _NEW_INSERT),
    (_MERGE + _UPDATE, _NEW_UPDATE),
    (_MERGE + _INSERT, _NEW_INSERT),
])
def test_merge(ctx, sql, expected):  # noqa: F811
    assert _functions(sql, ctx).strip() == expected


@pytest.mark.parametrize("sql", [
    _MERGE + "WHEN MATCHED AND t2.b>1 THEN UPDATE SET n=1",
    _MERGE + "WHEN MATCHED THEN DELETE",
    _MERGE + "WHEN MATCHED THEN UPDATE SET n=1 WHERE t2.b>1",
    _MERGE + "WHEN MATCHED THEN UPDATE SET id=t2.b " + _INSERT,          # changes a join column
    _MERGE + "WHEN NOT MATCHED THEN INSERT VALUES (t2.id, 1) WHERE t2.b>1",
    _MERGE.replace("from u", "from s.t") + _UPDATE + _INSERT,            # reads its own target
    _MERGE.replace("from u", "from T") + _UPDATE + _INSERT,
])
def test_other_merge_stays_and_is_reported(ctx, sql):  # noqa: F811
    converted = _functions(sql, ctx)
    assert converted == sql
    assert [f.text.lower() for f in find_vertica_leftovers(["x = '''", converted, "'''"])] == [
        "merge into"]


@pytest.mark.parametrize("sql, text", [
    ("select grouping() from t group by 1", "grouping()"),
    ("select (a-b) second from t", ") second"),
])
def test_unconverted_forms_are_reported(sql, text):
    assert [f.text for f in find_vertica_leftovers(["x = '''" + sql + "'''"])] == [text]
