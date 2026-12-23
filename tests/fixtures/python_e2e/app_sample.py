# -*- coding: utf-8 -*-
# A Vertica application script in the customers' style (see python_corpus), small enough
# to run. tests/e2e_python_app.py converts it and runs the result on the target.
import sys
from  vPythonFunctions  import *
conn=""
taskPosition=""
name="app_sample"
dates=sys.argv[1]
try:
    dicts={}
    vPama(dicts,dates)
    vStart(name,dates)
    ARG_OPTIME = dicts['ARG_OPTIME']
    verticaRP='VerticaDM'
    conn=getVerticaConn(name,verticaRP,conn,dates,taskPosition)

    taskPosition="check source"
    verticasql ='''select 1 from v2s_py_e2e.src where statis_date = '%(ARG_OPTIME)s' limit 1'''% vars()
    query=vQueryExe(verticasql,name,conn,dates,taskPosition)
    if query is None:
        raise Exception("no source data")

    taskPosition="temporary tables"
    verticasql = []
    verticasql.append('''
        create local temporary table tmp_cols (id int, tag varchar (60), code char (3))
        on commit preserve rows
        ''' % vars())
    verticasql.append('''insert into tmp_cols values (1, 'b', 'x'), (2, 'B', 'y')''' % vars())
    verticasql.append('''
        create local temporary table tmp_commit on commit preserve rows
        as select id, amount from v2s_py_e2e.src order by id segmented by hash(id) all nodes ksafe 1
        ''' % vars())
    verticasql.append('''
        CREATE LOCAL TEMPORARY TABLE tmp_upper
        AS SELECT id, amount FROM v2s_py_e2e.src SEGMENTED BY hash(id) ALL NODES
        ''' % vars())
    verticasql.append('''
        CREATE LOCAL TEMPORARY TABLE tmp_paren ON COMMIT PRESERVE ROWS
        AS (SELECT id, amount FROM v2s_py_e2e.src)
        ''' % vars())
    VerticaExe(verticasql,name,conn,dates,taskPosition)

    taskPosition="ordinary tables"
    verticasql = []
    verticasql.append('''CREATE TABLE v2s_py_e2e.t_upper AS SELECT id, amount FROM tmp_upper''' % vars())
    verticasql.append('''CREATE TABLE v2s_py_e2e.t_paren AS (SELECT id, amount FROM tmp_paren)''' % vars())
    verticasql.append('''CREATE TABLE v2s_py_e2e.t_with AS WITH x AS (SELECT id, amount FROM tmp_commit) SELECT id, amount FROM x''' % vars())
    verticasql.append('''CREATE TABLE v2s_py_e2e.t_hint AS /*+direct*/ SELECT id, amount FROM v2s_py_e2e.src''' % vars())
    verticasql.append('''create table v2s_py_e2e.t_cols (tag varchar (60), code char (3), n int)''' % vars())
    verticasql.append('''insert into v2s_py_e2e.t_cols select tag, code, id from tmp_cols''' % vars())
    VerticaExe(verticasql,name,conn,dates,taskPosition)

    taskPosition="functions"
    verticasql = []
    verticasql.append('''
        create table v2s_py_e2e.result as
        select id
              ,zeroifnull(amount) as amount0
              ,ifnull(amount, -1) as amount1
              ,datediff('day', t1, t2) as d_day
              ,datediff('DAY', t1, t2) as d_day_upper
              ,datediff(hh, t1, t2) as d_hour
              ,timestampdiff('minute', t1, t2) as d_minute
              ,timestampdiff(second, t1, t2) as d_second
              ,timestampdiff('month', t1, t2) as d_month
              ,case when getdate() - 1 < getdate() then 1 else 0 end as clock_ok
        from v2s_py_e2e.src where statis_date = '%(ARG_OPTIME)s'
        ''' % vars())
    VerticaExe(verticasql,name,conn,dates,taskPosition)
    vEnd(name,dates)
except Exception as e:
    vExcept(name,dates,taskPosition,e)
