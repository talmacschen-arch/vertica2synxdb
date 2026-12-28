#!/usr/bin/env python3
"""Live differential test of the SQL the python (application migration) job converts.

Every statement below runs as written on Vertica, goes through the python job, and the
converted form runs on the target; both results must be equal. The statements are put in
one script and converted through the real entrypoint, so the block scanner is included.

Each entry is ``(sql, options)``. Options:

  check     query to compare after a statement that returns nothing by itself
  gap       reason why the two sides are known to differ. Reported, does not fail the
            run; the run also says when such an entry starts to pass
  expected  rows the target must return. Vertica is not asked: the statement needs a
            function that only exists at the customer (strcat, strsplit) or on the target

It works in its own schema, ``v2s_py_e2e``, on BOTH sides: created here (the run stops if
it already exists) and dropped at the end. NOT collected by pytest. Run with the
``V2S_SRC_*`` / ``V2S_DST_*`` variables of ``e2e_m11.py``::

    python3 tests/e2e_python_sql.py
"""

import datetime
import decimal
import os
import re
import sys
import tempfile
import warnings

import vertica_python

from e2e_python_app import connect_target, convert

_HERE = os.path.dirname(os.path.abspath(__file__))
_CUSTOMER_SCRIPT = os.path.join(_HERE, "fixtures", "python_corpus", "scripts", "python_script",
                                "sp_dws_ct_vona_call_day.py")
_SCHEMA = "v2s_py_e2e"
_VARS = {"ARG_OPTIME": "20230920", "ARG_OPTIME_ISO": "2023-09-20",
         "ARG_OPTIME_3HDAY": "20230920"}

_ORAFCE = "needs the orafce library, not available on the target yet"
_TYPES = "depends on the column type"
_TS = "to_timestamp(%s,'yyyy-mm-dd hh24:mi:ss')"
_TS1, _TS2 = _TS % "ts1", _TS % "ts2"


def _setup():
    yield ("create local temporary table d0 (id int, s varchar(50), t varchar(50), n int, m int, "
           "f numeric(10,2), ts1 varchar(30), ts2 varchar(30), c1 varchar(14), c2 varchar(14), "
           "d8 varchar(8), tm timestamp ) on commit preserve rows", {})
    yield ("insert into d0 values (1,'a,b,c','x1y22',7,2,3.55,'2026-01-31 23:59:50',"
           "'2026-01-31 13:00:10','20260131235950','20260131130010','20260131',"
           "'2026-01-31 13:14:15')", {})
    yield ("insert into d0 values (2,'d,e','a.c',10,2,1.25,'2026-02-01 08:00:00',"
           "'2026-02-01 07:00:00','20260201080000','20260201070000','20260201',"
           "'2026-02-01 01:02:03')", {})
    yield ("insert into d0 values (3,null,'9z',null,4,null,null,null,null,null,'20260301',"
           "'2026-03-01 00:00:00')", {"check": "select * from d0"})


def _functions():
    for expression in (
            # current time
            "to_char((\"sysdate\"() - 1), 'yyyymmdd') = to_char(now() - interval '1 day', 'yyyymmdd')",
            '"sysdate"() is not null', "sysdate() is not null", "sysdate - 1 < now()",
            "getdate() - 1 < getdate()", "now() - 1 < now() and now() + 2 > now()",
            "randomint(10) between 0 and 10",
            # null handling
            "zeroifnull(n)", "zeroifnull(abs(n))", "ifnull(s, '-')", "isnull(n, 0)",
            "nvl(s, 'none')", "null", "decode(n, 7, 'seven', 'other')",
            # regular expressions
            "regexp_substr(t, '[0-9]+')", "regexp_substr(t, '[0-9]+', 1, 2)",
            "regexp_replace(t, '[0-9]+')", "regexp_replace(t, '[0-9]+', '')",
            "regexp_replace(t, '[0-9]', '#')", "regexp_replace(t, 'x', 'y')",
            "regexp_replace(s, ',', ';')", r"regexp_replace(t, '([0-9])', '<\1>')",
            "regexp_replace(t, '.', 'q')", "regexp_replace(t, '$', '!')", "regexp_replace(t, '^', '!')",
            "regexp_replace(nvl(t,''), '[0-9]+', '')",
            r"regexp_replace(t, '\.', '-')",
            "regexp_like(t, '[0-9]')", "regexp_like(t, 'X', 'i')", "regexp_not_like(t, '[0-9]')",
            "regexp_count(t, '[0-9]')",
            # window functions with a default value
            "lead(s, 1, 0) over(order by id)", "lead(n, 1, 0) over(order by id)",
            "lag(s, 1, 0) over(order by id)", "lag(n, 1, 0) over(order by id)",
            # division
            "n/4", "n/4 as x", "round(n/m, 2)", "round(n/m*100, 2)", "round(n/m/4, 3)",
            "n/m", "n / m as x", "n/4*100", "-n/m", "(n+m)/(m+1)", "n/m/3", "f/n", "n/nullif(m,0)",
            "cast(n/m as numeric(10,2))", "case when m=0 then 0 else n/m end",
            "timestamp '2026-01-01' + (tm - timestamp '2026-01-01')/2",
            "'a/b' || s", "to_char(tm, 'yyyy/mm/dd')", "n /* a/b */", "n/m, 'c/d'",
            # date arithmetic
            _TS1 + " + 1", _TS1 + " - 1.5", "to_timestamp(d8,'yyyymmdd') + 1",
            "to_timestamp(c1,'YYYYMMDDhhmiss')", "'%(ARG_OPTIME_ISO)s'::timestamp - 1",
            "ts1::timestamp >= '%(ARG_OPTIME_ISO)s'::timestamp-89", "ts1::timestamp + 1.5",
            "ts1::datetime", "ts1::datetime - 1", "hour(ts1::datetime)",
            "d8::timestamp - 1 < '%(ARG_OPTIME)s'::timestamp + 2",
            "minute(tm)", "hour(tm)", "hour(%s)" % _TS1, "hour(tm - timestamp '2026-01-01 09:00:00')",
            "day(tm)", "week(tm)", "week(d8::date)", "week('2026-02-01')",
            "timestampdiff('week', timestamp '2026-01-01', tm)",
            "timestampdiff(week, tm, to_timestamp('20250105','yyyymmdd'))",
            "datediff('day', %s, %s)" % (_TS2, _TS1), "datediff('day', d8::date, date '2026-03-05')",
            "datediff('second', %s, %s)" % (_TS2, _TS1),
            "timestampdiff('hour', %s, %s)" % (_TS2, _TS1),
            "timestampdiff('minute', %s, %s)" % (_TS2, _TS1),
            "timestampdiff('month', timestamp '2025-01-15', tm)",
            "timestampdiff('year', timestamp '2024-06-15', tm)",
            # before 2000, and more seconds than a 32-bit integer holds
            "datediff('day', date '1999-12-01', date '1999-12-31')",
            "datediff('month', timestamp '1900-01-01', tm)",
            "datediff('second', timestamp '1900-01-01', tm)",
            # types
            "cast(f as number(10,1))", "cast(ts1 as datetime)", "cast(ts1 || '' as datetime)",
            "cast(f as int)"):
        yield "select id, %s from d0" % expression, {}

    for unit in ("integer", "int"):  # Vertica returns a garbage number for a null row
        yield ("select id, cast((%s - %s) second as %s) from d0 where ts1 is not null"
               % (_TS1, _TS2, unit), {})
        yield ("select id, cast((to_timestamp(c1,'yyyyMMddhh24miss') - to_timestamp(c2,"
               "'yyyyMMddhh24miss')) second as %s) from d0 where c1 is not null" % unit, {})
    for year in range(2020, 2029):  # every weekday a year can start on, and leap years
        yield "select " + ", ".join(
            "week(date '%d-%s')" % (year, day)
            for day in ("01-01", "01-04", "01-07", "02-29" if year % 4 == 0 else "02-28", "12-27",
                        "12-31")), {}
    yield "select n, m, grouping_id(n, m), count(*) from d0 group by rollup(n, m)", {}
    yield "select id from d0 where regexp_like(t, '^[0-9]') = 0", {}
    yield "select id, round(sum(n)/sum(m), 2) from d0 group by id", {}
    yield "select id from d0 --?? note ??", {}
    yield "select id from d0 --note??", {}

    one_group = "over(partition by 1 order by id)"
    yield "select strcat(s using parameters separator=';') %s from d0" % one_group, {
        "expected": [("a,b,c;d,e",)]}
    yield "select strcat(nvl(s,'-') || t using parameters separator=';') %s from d0" % one_group, {
        "expected": [("a,b,cx1y22;d,ea.c;-9z",)]}
    yield "select strcat(s) %s from d0" % one_group, {"expected": [("a,b,c, d,e",)]}
    yield "select strcat(s using parameters separator=';') over(partition by 1) from d0 where id=1", {
        "expected": [("a,b,c",)]}
    yield "select strcat(s) over(partition by 1) from d0 where id=1", {"expected": [("a,b,c",)]}
    yield "select id, strcat(s) from d0 where id < 3 group by id", {
        "expected": [(1, "a,b,c"), (2, "d,e")]}
    for call in ("strsplit(s)", "strsplit(s using parameters separator=',')", "strsplit(nvl(s,''))"):
        yield "select id, %s over(partition by id) from d0 where id=2" % call, {
            "expected": [(2, "d"), (2, "e")]}

    # Known to differ.
    for expression, reason in (
            ("f::numeric(10,2) * 2", "rule adds ::text"),
            ("regexp_instr(t, '[0-9]')", _ORAFCE),
            ("tm + 1", _TYPES), ("d8 = 20260131", _TYPES)):
        yield "select id, %s from d0" % expression, {"gap": reason}


def _tables():
    a, p = _SCHEMA + ".a", _SCHEMA + ".p"
    all_a = {"check": "select id, s, n from %s" % a}
    yield "create table %s (id int, s varchar (20), n int)" % a, {}
    yield ("insert /*+ direct */ into %s select 1,'x',5 union all select 2,'y',6 "
           "union all select 3,null,7" % a, all_a)
    yield "update %s set n = n + 1 where id = 1" % a, all_a
    yield "delete /*+direct*/ from %s where id = 3" % a, all_a
    yield "insert into %s (id, s, n) select id+10, null as s, n from %s" % (a, a), all_a
    yield "comment on table %s is 'hello'" % a, {}
    yield "comment on column %s.id is 'hello'" % a, {}
    yield "alter table %s add column extra varchar(10)" % a, all_a

    # The table must exist and hold what the statement asked for.
    def create(name, rest, **options):
        table = "%s.%s" % (_SCHEMA, name)
        return ("create table %s %s" % (table, rest),
                dict(options, check="select * from %s" % table))

    for number, constraint in enumerate(("primary key (id) disabled", "unique (id) disabled")):
        yield create("pk%d" % number, "(id int not null, s varchar(20) not null default 'q', "
                     "constraint c%d %s)" % (number, constraint))
    yield create("defaults", "(a varchar(5) default 'x', b date default current_date, "
                 "c timestamp default sysdate, d number(10,2), e datetime)")
    yield create("nulls", "as select 1 as a, null as b, 'x' as c")
    yield create("seg", "(id int, s varchar(20)) segmented by hash(id) all nodes")
    yield create("seg_sorted", "(id int, s varchar(20)) order by id segmented by hash(id) all nodes "
                 "ksafe 1")
    yield create("sorted", "(id int, s varchar(20)) order by id, s")
    yield create("unseg", "(id int, s varchar(20)) unsegmented all nodes")
    yield create("seg_as", "as select id, s from %s order by id segmented by hash(id) all nodes" % a)
    yield create("part_bare", "(id int, statis_date varchar(8) not null) partition by statis_date")
    yield create("copy", "like %s" % a)
    yield create("copy_defaults", "like %s.defaults" % _SCHEMA)
    yield ("insert into %s.copy_defaults (d) values (1)" % _SCHEMA), {
        "check": "select a, d from %s.copy_defaults" % _SCHEMA}

    def temp(name, rest, **options):
        return ("create local temporary table %s %s" % (name, rest),
                dict(options, check="select * from %s" % name))

    yield temp("tmp_seg", "(id int, s varchar(5)) on commit preserve rows order by id "
               "segmented by hash(id, s) all nodes ksafe 1")
    yield temp("tmp_as", "on commit preserve rows as /*+direct*/ select id, s from %s" % a)
    # The window's own ORDER BY is not the table's sort order.
    # 27 rows, so that a lost ORDER BY cannot give the right ranking by chance.
    ranked = ("select q.id, row_number() over(partition by q.m order by q.id desc) rn from (select "
              "a.id*9+b.id*3+c.id as id, a.m from d0 a cross join d0 b cross join d0 c) q")
    yield temp("tmp_window", "on commit preserve rows as " + ranked)
    yield create("window_as", "as " + ranked)
    yield create("window_seg", "as %s segmented by hash(id) all nodes" % ranked)
    yield temp("tmp_window_seg", "on commit preserve rows as %s order by id segmented by hash(id) "
               "all nodes" % ranked)
    yield temp("tmp_unseg", "(id int, s varchar(5)) on commit preserve rows unsegmented all nodes")
    yield temp("tmp_delete", "(id int, s varchar(5)) on commit delete rows")

    # Partitioned table, with the values the shipped partition rule creates.
    rows = {"check": "select * from %s" % p}
    yield "create table %s (id int, statis_date varchar(8) not null) partition by (statis_date)" % p, {}
    yield "insert into %s select 1,'20230920' union all select 2,'20230921'" % p, rows
    yield ("select * from (select statis_date, row_number() over(partition by statis_date "
           "order by id) rn from %s) q where rn=1" % p, {})
    yield "select drop_partition('%s', '%%(ARG_OPTIME)s')" % p, {
        "expected": [(2, "20230921")], "check": "select * from %s" % p}


def _customer_insert():
    """The INSERT ... SELECT of a real customer script, on generated rows."""
    with open(_CUSTOMER_SCRIPT, encoding="utf-8") as f:
        block = next(b for b in re.findall(r"'''(.*?)'''", f.read(), re.S)
                     if "row_number()over" in b)
    source, target = _SCHEMA + ".commu", _SCHEMA + ".call_day"
    block = re.sub(r"\w+\.tb_dws_ct_vona_commu_day\b", source, block)
    block = re.sub(r"\w+\.tb_dws_ct_vona_call_day\b", target, block)

    inner = re.search(r"FROM \(select(.*?),row_number", block, re.S).group(1)
    columns = [c.strip() for c in inner.split(",")]
    numbers = set(re.findall(r"sum\(a\.(\w+)\)", block))
    result = [c.strip() for c in re.search(r"\((.*?)\)", block, re.S).group(1).split(",")]
    yield "create table %s (%s)" % (source, ", ".join(
        "%s %s" % (c, "int" if c in numbers else "varchar(30)") for c in columns)), {}
    yield "create table %s (%s)" % (target, ", ".join("%s varchar(30)" % c for c in result)), {}

    def value(column, i):
        if column == "statis_date":
            return "'20230920'" if i < 9 else "'20230921'"
        if column == "call_id":
            return "'call%d'" % (i % 3)
        if column == "inter_idx":
            return "'%d'" % i
        return str(i % 2) if column in numbers else "'%s%d'" % (column[:20], i % 4)

    for i in range(10):
        yield "insert into %s values (%s)" % (source, ", ".join(value(c, i) for c in columns)), {}
    yield block.strip().rstrip(";"), {"check": "select * from %s" % target}


def _reported():
    """SQL forms reported from earlier migrations, reduced to one expression each."""
    yield ("create local temporary table x0 (id int, v varchar(20), vi varchar(20), d float, "
           "b int, nm numeric(10,2), t varchar(60), ts varchar(30), g varchar(10), tm timestamp) "
           "on commit preserve rows", {})
    yield ("insert into x0 values (1,'4.00','12',1.5,9000000000,2.50,'a+b+c',"
           "'2026-01-31 13:59:50','x','2026-01-31 13:14:15')", {})
    yield ("insert into x0 values (2,'30.00','7',2.5,3,3.50,'0012-3 4:5',"
           "'2026-02-01 00:10:00','y','2026-02-01 01:02:03')", {})
    yield ("insert into x0 values (3,null,null,null,null,null,null,null,'x',null)",
           {"check": "select * from x0"})

    for expression in (
            "g || b", "decode(d,1.5,1,0)", "decode(b,3,1,d)", "decode(b,3,1,4,2.5,5,7)",
            "decode(g,'x','1','y','2','z','3','a','4','b','5','c','6','d','7',g)",
            "decode(id,1,g||t,null)", "to_char(to_timestamp('1700000000'),'yyyymm')",
            "cast('2310271618260172214' as int)", "datediff(s,tm,tm)",
            "datediff(dd,'2026-01-01',tm)", "d::number(20,2)", "nvl(b,'0')", "nvl(b,d)", "nvl(d,0)",
            "nvl(id,b)", "nvl(nm,0)", "nvl(id,nm)", "nvl(t,g)", "nvl2(g,'a','b')",
            "regexp_substr(t,'[^+]+',1,3)", "substrb(t,1,3)",
            r"regexp_substr('no:123,to','(?<=no\\:).*?(?=,to)')", "to_char(g)", "hash(g) is not null",
            "trunc(b,2)", "trunc(id/7*100,2)", "round(id/7*100,2.0)::numeric(20,2)", "6/3.0",
            "timestampdiff(second,tm,tm)", "regexp_like(vi,'^[0-9]{2}$')", "instr(t,'+',1,2)",
            "to_number(v)", "to_char(to_timestamp(ts,'yyyy-mm-dd hh24:mi:ss')-1,'yyyymmdd')",
            "'w' || to_char(week('20231026'))", "to_char(tm)", "to_char(b)",
            "length(translate(substr(to_char(now()),12,8),':',''))",
            "decode(sign(instr(t,'+')-1),-1,decode(substr(t,3),'',substr(t,1,1),'p'),'q')",
            "instr(t,'+')", "instr(t,'+',3)", "nvl(tm,'2026-01-01'::timestamp)", "nvl2(b,1,0)",
            "sum(v) over(partition by g)", "isutf8(t)", "trunc(d,1)", "trunc(tm)",
            "timestampadd(mi,30,tm)", "timestampadd(s,30,tm)", "timestampadd(minute,30,tm)",
            "timestampadd(second,30,tm)", "timestampadd(hour,30,tm)", "timestampadd(dd,30,tm)",
            "timestampadd('minute',30,tm)",
            "timestampadd('month',1,tm)", "trunc(4.35::float,2)", "instr(t,'+',-1)",
            "instr(t,'+',3,1)", "instr(t,'+',-1,2)",
            "regexp_replace(t,'-','')", "regexp_replace(t,'-| ','')",
            "regexp_replace(substr(ts,1,10),'-','')", "regexp_replace(substr(t,1,5), '^(0+)', '')",
            "regexp_replace(regexp_replace(ts,'-',''),':','')",
            "substr(regexp_replace(ts,'-| |:',''),1,8)", "regexp_replace('00120','^(0*+)','')",
            "regexp_replace(nvl(t,'(,'),\n '[0-9]+', ')')", "regexp_replace(trim(t),'[+]')",
            "regexp_replace(t,'[a-c]','x',1,0)",
            "1,day(tm)", "year(tm),month(tm)",
            "to_char(to_timestamp(ts,'yyyy-mm-dd hh:mi:ss'),'yyyymmddhh24miss')",
            "to_char(tm,'yyyymmddhhmiss')", "to_char(tm,'hh:mi')", "to_char(tm,'hh')",
            "to_char(tm,'hh12:mi')",
            "cast('2310271618260172214' as integer)", "'2310271618260172214'::int",
            "sum(case when g='x' then b end) over()::int", "(g='x')::int", "cast(g='x' as integer)",
            "(d*2)::int", "cast(d as number)", "d::number", "'1.55'::number", "nm::number(8,1)",
            "id as 'endtime'", "id as '\u540d\u79f0'", "id as 'End'",
            "median(b) over(partition by g)", "median(d) over(partition by id>9)",
            "median(nvl(d,0)) over()", "timestampadd(month,1,tm)", "timestampadd(ss,30,tm)",
            "to_char(to_timestamp(substr(ts,1,10),'yyyy-mm-dd') + 1.25,'yyyymmddhh24')",
            "to_char(to_timestamp(ts,'yyyy-mm-dd') + 1.25,'yyyymmddhh24')"):
        yield "select id, %s from x0" % expression, {}

    for reason, expressions in (
            (_ORAFCE, ("regexp_instr(t,'b')", "regexp_replace(t,'[0-9]','x',3)")),
            ("a dot also matches a line break on the target", (
                "regexp_replace('a' || chr(10) || 'b','a.b','x')",)),
            ("a backspace on the target, listed in conversion_check.txt", (
                r"regexp_replace('foo bar','\bbar','x')",)),
            (_TYPES, (
                "vi * 2", "vi + 1", "id || b", "datediff(mi,tm,tm+1/24)",
                "lpad(to_char(id || rank() over(partition by g order by id desc)),18,'0')")),
            ("NaN on Vertica, null on the target, for a single row", (
                "round(stddev(b) over(partition by g),4)",))):
        for expression in expressions:
            yield "select id, %s from x0" % expression, {"gap": reason}

    # Whole statements.
    yield "select id from d0 where d8 <= '%(ARG_OPTIME)s' || '01'", {}
    yield ("select id from x0 where substr(ts,1,10)='2026-01-31' "
           "and ts <> '2026-01-31' || ' 00:00:00'"), {}
    yield "select g, nvl(b,0) from x0 group by g, nvl(b,0)", {}
    yield ("select case when s is null then '-' else s end x, count(*) from d0 "
           "group by rollup(case when s is null then '-' else s end)"), {}
    yield "select nvl(g,'-') p, sum(id) from x0 group by rollup(g) order by nvl(g,'-')", {}
    yield ("select nvl(g,'-'), count(distinct decode(id,1,g||id,null)) from x0 "
           "group by rollup(g)"), {}
    yield ("select case when g is not null then max(vi) else '-' end p, count(distinct(case when "
           "id<3 then g||id else null end)) from x0 group by cube(g,id)"), {}
    yield "select 'all' p, g, count(*) from x0 group by grouping sets((g),()) order by p, g", {}
    yield ("select g, sum(id), row_number() over(partition by 'all' order by sum(id) desc) "
           "from x0 group by grouping sets((g),())"), {}
    yield ("with q as (select '20231027' statis_date, id from x0) select statis_date, id from q "
           "union select '20231028', 9"), {}
    yield ("select id, strsplit(s\n using parameters separator=',') over(partition by id\n ,m) k "
           "from d0 where id=2"), {"expected": [(2, "d"), (2, "e")]}
    yield "select strcat(to_char(nvl(s,'-')))over(partition by m) from d0 where id=1", {
        "expected": [("a,b,c",)]}
    yield "select strcat(to_char(g)) from x0 where id=1", {"expected": [("x",)]}
    yield ("create local temporary table xt1 (id int\n, s varchar(5)\n)\nON COMMIT PRESERVE ROWS\n"
           "SEGMENTED BY hash( id\n , s\n ) ALL NODES"), {"check": "select * from xt1"}

    yield "select g, sum(v) from x0 group by g", {}
    yield "select avg(v) from x0", {}
    for condition in ("b = vi", "vi = 12", "id < 3 and (case when g='x' then 1 else 0 end)"):
        yield "select id from x0 where " + condition, {"gap": _TYPES}
    yield "select a.id from x0 a join x0 b on a.d = b.v", {"gap": _TYPES}
    yield "select b from x0 union all select null as b", {}
    yield "select b from (select null as b union all select b from x0) q where b > 1", {}
    yield "select id, b is null as e from x0", {}
    yield ("select g, null as r from x0 where id=1 union all "
           "select g, rank() over(order by id) as r from x0"), {}
    yield "select to_char(to_date(d8,'yyyymm'),'yyyymm') from d0", {}
    yield "select 'all' p, g, count(*) from x0 group by 'all', g", {}
    yield "select id, g, grouping_id(), count(*) from x0 group by rollup(id,g)", {}
    yield "select g, max(vi='12') from x0 group by g", {}
    yield "select min(id=1) from x0", {}
    yield ("select g, case when max(vi='7') then 'a' else 'b' end from x0 group by g"), {}
    yield ("select id, (to_timestamp(ts,'yyyy-MM-dd HH24:mi:ss')\n -to_timestamp(case when g='x' "
           "then '2026-01-31 13:59:40' else ts end,'yyyy-MM-dd HH24:mi:ss'))second w from x0"), {
        "expected": [(1, 10), (2, 0), (3, None)]}
    yield ("select id, s from (select id, strsplit(s using parameters separator=',') "
           "over(partition by id) from d0 where id=2) h group by id, s"), {
        "expected": [(2, "d"), (2, "e")]}
    yield ("select id, strcat(s using parameters separator=';') over (partition by id order by d8 "
           "asc) as f from d0 where id < 3"), {
        "expected": [(1, "a,b,c"), (2, "d,e")]}

    yield "select g, min(vi='12'), max(id>1) from x0 group by g", {}
    yield "select id, max(d>2) over(partition by g) from x0", {}
    yield "select 'all' p, g, count(*) from x0 where id > 9 group by 'all', g", {}
    yield "select g, id, grouping_id() from x0 group by g, cube(id)", {}
    yield "select id, g, GROUPING_ID() from x0 group by grouping sets((id,g),(id),())", {}
    yield ("select g, n from (select g, grouping_id() n from x0 group by rollup(g)) q "
           "where n = 1"), {}
    # strcat and strsplit are functions of the customer's: one row per partition
    yield ("select m, strcat(to_char(id) using parameters separator='-') over(partition by m "
           "order by id desc) from d0 where id in (1,2) order by m"), {
        "expected": [(2, "2-1")]}
    yield ("select f from (select strcat(g using parameters separator='-') over(partition by v is null"
           "\n order by id) as f from x0 where id in (1,2,3)) q"), {"expected": [("x-y",), ("x",)]}

    # One table each: a statement that fails must not change what the next one finds.
    def table(name):
        return "create table %s.%s (id int, s varchar(20), n int)" % (_SCHEMA, name), {}

    def filled(name):
        return {"check": "select id, s, n from %s.%s" % (_SCHEMA, name)}

    for name in ("x_null", "x_with", "x_merge", "x_plain", "x_stats"):
        yield table(name)
    yield ("insert into %s.x_plain (id,s,n) select id, b, null n from x0" % _SCHEMA,
           filled("x_plain"))
    yield "create table %s.x_as as select distinct * from %s.x_plain where id<3" % (
        _SCHEMA, _SCHEMA), {"check": "select * from %s.x_as" % _SCHEMA}
    yield "select purge_table('%s.x_plain')" % _SCHEMA, {
        "expected": [(3,)], "check": "select count(*) from %s.x_plain" % _SCHEMA}
    yield "insert into %s.x_null (id,s,n) select 1,'x', null as n" % _SCHEMA, dict(
        filled("x_null"))
    yield ("insert into %s.x_null select id, null as s, null as n from x0 group by id"
           % _SCHEMA), filled("x_null")
    yield ("insert /*+ direct*/ into %s.x_with (id,s,n) with q as (select id,g from x0) "
           "select id,g,null as n from q where id=1 union all "
           "select id,g,rank() over(order by id) as n from q where id=2" % _SCHEMA), dict(
        filled("x_with"))
    yield "insert into %s.x_merge values (1,'old',5)" % _SCHEMA, {}
    yield ("MERGE /*+direct*/ INTO %s.x_merge t1 USING (select id, g, b from x0) t2 ON "
           "(t1.id=t2.id) WHEN MATCHED THEN UPDATE SET n=t1.n+1 WHEN NOT MATCHED THEN "
           "INSERT (id,s,n) VALUES (t2.id,t2.g,t2.b)" % _SCHEMA), dict(
        filled("x_merge"))
    # A case expression, a changed value used by the other branch, no alias, a comment; then one
    # branch only, twice.
    yield ("merge into %s.x_merge using (select 1 id, 'n1' g union all select 7, 'n7') q "
           "on x_merge.id = q.id when not matched then insert (id,s,n) values (q.id, q.g, "
           "case when q.id > 5 then 70 end) -- new\n when matched then update set "
           "n = case when x_merge.n > 5 then x_merge.n * 10 else 0 end, s = q.g" % _SCHEMA), \
        filled("x_merge")
    for _ in range(2):
        yield ("merge into %s.x_merge t using (select 8 id) q on (t.id = q.id) "
               "when not matched then insert (id, s) values (q.id, 'x''y')" % _SCHEMA), \
            filled("x_merge")
        yield ("merge into %s.x_merge t using (select 8 id) q on (t.id = q.id) "
               "when matched then update set n = nvl(t.n, 0) + 1" % _SCHEMA), filled("x_merge")
    yield "select analyze_statistics('%s.x_stats')" % _SCHEMA, {
        "expected": [(0,)], "check": "select count(*) from %s.x_stats" % _SCHEMA}


def _script(statements):
    return "verticasql = []\n" + "".join(
        "verticasql.append('''%s ''' %% vars())\n" % sql for sql in statements)


def _statements(path):
    with open(path, encoding="utf-8") as f:
        blocks = re.findall(r"hdsql\.append\('''(.*?)'''\s*%\s*vars\(\)\)", f.read(), re.S)
    return [_fill(b) for b in blocks]


def _fill(sql):
    return re.sub(r"%\((\w+)\)s", lambda m: _VARS[m.group(1)], sql)


def _convert_statements(statements, extra=()):
    work = tempfile.mkdtemp(prefix="v2s_py_sql_", dir=os.environ.get("V2S_E2E_WORKDIR"))
    sample = os.path.join(work, "source", "statements.py")
    os.makedirs(os.path.dirname(sample))
    with open(sample, "w", encoding="utf-8") as f:
        f.write(_script(statements))
    return _statements(convert(work, sample, extra))


def _plain(value):
    """Drop differences between the two drivers, not between the values."""
    if isinstance(value, (int, float, decimal.Decimal)):  # bool is an int
        return round(float(value), 4)
    if isinstance(value, datetime.datetime):
        return value.replace(tzinfo=None).isoformat()
    return value if value is None else str(value)


def _run(cur, sql):
    """Rows (sorted, as neither side promises an order), or the error as text."""
    try:
        cur.execute(sql)
        rows = cur.fetchall() if cur.description else []
    except Exception as e:  # noqa: BLE001 - two drivers, any error is a result here
        return "ERROR " + " ".join(str(e).split())[:200]
    return sorted((tuple(_plain(v) for v in row) for row in rows), key=repr)


def _compare(cases, converted, src, dst):
    """Returns (failures, gaps, gaps that pass now)."""
    failures, gaps, closed = 0, 0, 0
    for (sql, options), target_sql in zip(cases, converted):
        check = options.get("check")
        dst_rows = _run(dst, target_sql)
        if "expected" in options:
            src_rows = sorted((tuple(_plain(v) for v in r) for r in options["expected"]), key=repr)
        else:
            src_rows = _run(src, _fill(sql))
        source_ok = isinstance(src_rows, list)
        if check and source_ok and isinstance(dst_rows, list):
            dst_rows = _run(dst, check)
            if "expected" not in options:
                src_rows = _run(src, check)
                source_ok = isinstance(src_rows, list)
        elif not check and "expected" not in options and source_ok and isinstance(dst_rows, list) \
                and not re.match(r"\s*(?:select|with)\b", sql, re.I):
            src_rows = dst_rows = []  # DML: Vertica returns a row count
        same = source_ok and src_rows == dst_rows
        gap = options.get("gap")
        if same:
            verdict = "GAP CLOSED, remove the mark" if gap else "PASS"
            closed += bool(gap)
        elif gap and source_ok:
            verdict = "GAP (%s)" % gap
            gaps += 1
        else:
            verdict = "FAIL"
            failures += 1
        print("  %-6s %s" % (verdict, " ".join(sql.split())[:130]))
        if not same:
            print("         converted: %s\n         source:    %s\n         target:    %s" % (
                " ".join(target_sql.split())[:300], str(src_rows)[:300], str(dst_rows)[:300]))
    return failures, gaps, closed


def _check_truncate_option(dst):
    """--behavior-option-python-conversion-change-drop-partition: empties the partition
    and keeps it, also when the partition did not exist before."""
    table = _SCHEMA + ".p"
    failures = 0
    for day in ("20230921", "20230925"):
        statements = _convert_statements(
            ["select drop_partition('%s', '%s') " % (table, day)],
            ["--behavior-option-python-conversion-change-drop-partition", "true"])
        results = [_run(dst, s) for s in statements]
        ok = len(results) == 2 and all(isinstance(r, list) for r in results)
        ok = ok and _run(dst, "select * from %s where statis_date='%s'" % (table, day)) == []
        ok = ok and _run(dst, "insert into %s values (7,'%s')" % (table, day)) == []
        failures += not ok
        print("  %-6s drop_partition as add + truncate, %s %s" % (
            "PASS" if ok else "FAIL", day, "" if ok else results))
    return failures


def main():
    warnings.simplefilter("ignore")  # Vertica CE warns about k-safety on every connect
    cases = [c for part in (_setup, _functions, _tables, _customer_insert, _reported) for c in part()]
    converted = _convert_statements([sql for sql, _options in cases])
    assert len(converted) == len(cases), "%d statements became %d" % (len(cases), len(converted))

    source = vertica_python.connect(
        host=os.environ["V2S_SRC_HOST"], port=int(os.environ.get("V2S_SRC_PORT", "5433")),
        user=os.environ.get("V2S_SRC_USER", "dbadmin"), database=os.environ["V2S_SRC_DB"],
        password=os.environ["V2S_SRC_PWD"], autocommit=True)
    target = connect_target()
    target.autocommit = True
    src, dst = source.cursor(), target.cursor()
    created = []
    try:
        for cur in (src, dst):
            cur.execute("create schema " + _SCHEMA)  # fails if it exists: not ours to drop
            created.append(cur)
        failures, gaps, closed = _compare(cases, converted, src, dst)
        failures += _check_truncate_option(dst)
    finally:
        for cur in created:
            cur.execute("drop schema %s cascade" % _SCHEMA)
        source.close()
        target.close()
    print("%s: %d statements, %d failed, %d known gaps, %d gaps closed" % (
        "FAIL" if failures else "PASS", len(cases), failures, gaps, closed))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
