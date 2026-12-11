#!/usr/bin/python
# -*-coding:utf-8 -*-

import sys
from  pythonFunctions import *
from  vPythonFunctions  import *
from  vPythonFunctionsTSession  import *

#**********************************
#获得输入参数
#**********************************

name = sys.argv[0][sys.argv[0].rfind(os.sep)+1:].replace('.py','')
dates=sys.argv[1]
taskPosition=""
conn=""
try:
    #**********************************
    #源表声明
    #**********************************
    #**********************************
    #临时表声明
    #**********************************
    tmp_tb_dw_mc_day=""
    #**********************************
    #目标表声明
    #**********************************
    target_tb_rp_mc_day=""
    #**********************************
    #传递日期参数
    #**********************************
    dicts={}
    Pama(dicts,dates)
    #**********************************
    #对程序实例进行加锁
    #**********************************
    vStart(name,dates)
    #**********************************
    #获得日期参数
    #**********************************
    ARG_TODAY                 = dicts['ARG_TODAY']                    #获得yyyymmddhh格式的当前日期
    ARG_TODAY_ISO             = dicts['ARG_TODAY_ISO']                #获得yyyy-mm-dd hh格式的当前日期
    ARG_OPTIME                = dicts['ARG_OPTIME']                   #获得yyyymmdd格式的数据日期


    #*************************************************************************************************************
    #SQL体，程序开始处理
    #*************************************************************************************************************
    #**********************************
    #判断数据源是否存在
    #**********************************
    #verticaDW='VerticaDWS'
    #verticaDIM='VerticaDIM'
    verticaRP='VerticaDM'
    conn=getVerticaConn(name,verticaRP,conn,dates,taskPosition)

    verticaRP='verticaRP'
    conn=getVerticaConn(name,verticaRP,conn,dates,taskPosition)

    verticaRP='verticaDWS'
    conn=getVerticaConn(name,verticaRP,conn,dates,taskPosition)

    verticaDW='verticaDW'
    conn=getVerticaConn(name,verticaDW,conn,dates,taskPosition)

    verticaDIM='verticaDIM'
    conn=getVerticaConn(name,verticaDIM,conn,dates,taskPosition)

    taskPosition="判断数据源1"
    verticasql ='''select 1 from csapdws.tb_dws_ct_cti_ivr_query_handle_list_day where statis_date = '%(ARG_OPTIME)s' limit 1'''% vars()
    query=vQueryExe(verticasql,name,conn,dates,taskPosition)
    if query is None:
        errMsg="tb_dws_ct_cti_ivr_key_trace_list_day 没有统计当日数据"
        vExcept(name,dates,taskPosition,errMsg)

    
    #**********************************
    #清空目标表
    #**********************************
    taskPosition="清空Vertica目标表数据day"
    verticasql = []
    verticasql.append('''select drop_partition('csapdm.tb_dm_ct_cti_ivr_query_handle_day', '%(ARG_OPTIME)s')'''% vars())
    VerticaExe(verticasql, name, conn, dates,taskPosition)

    
    #**********************************
    #程序运行结束，释放对程序的加锁
    #**********************************
    vEnd(name,dates)
except Exception,e:
    vExcept(name,dates,taskPosition,e)
finally:
    #关闭会话，释放连接
    if hasattr(conn, "close") and callable(conn.close):
        conn.close()
        print("the connection is closed successfully!")
