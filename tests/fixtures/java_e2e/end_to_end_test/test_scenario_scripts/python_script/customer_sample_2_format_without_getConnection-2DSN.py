#!/usr/bin/python
# -*-coding:utf-8 -*-

import sys
from  pythonFunctions  import *
from  vPythonFunctions  import *

#**********************************
#获得输入参数
#**********************************

name = sys.argv[0][sys.argv[0].rfind(os.sep)+1:].replace('.py','')
dates=sys.argv[1]

try:
    #**********************************
    #源表声明
    #**********************************
    source_tb_ods_mc_day="csapdw.tb_dw_ct_86hl_10086_satisfy_list_tmp_day"
    source_tb_ods_mc_day2="csapdw.tb_dw_ct_ngcs_cct_contact_day"
    source_tb_ods_mc_day3="csapdw.tb_dw_ct_ngcs_wf_proces_day"
    source_tb_ods_mc_day4="csapdw.tb_dw_ct_ngcs_cct_call_ext_info_day"
    source_tb_ods_mc_day5="csapdw.tb_dw_ct_ngcs_wf_service_request_day"
    #**********************************
    #临时表声明
    #**********************************
    #**********************************
    #目标表声明
    #**********************************
    target_tb_dwd_mc_day="csapdw.tb_dw_ct_86hl_10086_satisfy_list_tmp_day"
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
    ARG_TODAY                 = dicts['ARG_TODAY']                    #获得yyyyMMddhhmmss格式的当前日期
    ARG_TODAY_ISO             = dicts['ARG_TODAY_ISO']                #获得yyyy-MM-dd hh:mm:ss格式的当前日期
    ARG_OPTIME                = dicts['ARG_OPTIME']                   #获得yyyymmdd格式的数据日期
    ARG_OPTIME_ISO            = dicts['ARG_OPTIME_ISO']               #获得yyyy-mm-dd格式的数据日期

    #*************************************************************************************************************
    #SQL体，程序开始处理
    #*************************************************************************************************************
    VerticaDW='VerticaDW'

    verticaHZJ='VerticaHZJ'

    #**********************************
    #判断数据源是否存在;
    #**********************************
    taskPosition="判断数据源1是否存在"
    verticasql ='''select 1 from csapdw.tb_dw_ct_86hl_10086_satisfy_list_tmp_day where statis_date='%(ARG_OPTIME)s' limit 1'''% vars()
    query=vQueryExe(verticasql, name, VerticaDW, dates,taskPosition)
    if query is None:
        errMsg=source_tb_ods_mc_day
        vExcept(name,dates,taskPosition,errMsg)


    VerticaExe(verticasql, name, 'mysql_xyz', dates,taskPosition)

    #**********************************
    #清空临时表
    #**********************************
    taskPosition="清空临时表"
    verticasql = []
    verticasql.append('''truncate table csapdw.tb_dw_ct_86hl_10086_satisfy_list_opt_1tmp '''% vars())
    VerticaExe(verticasql, name, verticaHZJ, dates,taskPosition)



    #**********************************
    #程序运行结束，释放对程序的加锁
    #**********************************
    vEnd(name,dates)
except Exception,e:
    vExcept(name,dates,taskPosition,e)







