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
    #创建临时表
    #**********************************
    taskPosition="创建临时表tb_dm_ct_cti_ivr_query_handle_day_tmp0"
    verticasql = []
    verticasql.append('''
                   create local temporary table tb_dm_ct_cti_ivr_query_handle_day_tmp0
                   (
                     hour_period             varchar(2)
                    ,half_hour               varchar(2)
                    ,cust_prov_code          varchar(20)
                    ,cust_star_level_name    varchar(75)
                    ,user_brand_code         varchar(5)
                    ,gl_type                 int
                    ,global_type             varchar(20)
                    ,global_name             varchar(20)
                    ,tenant_id               varchar(32)
                    ,platform_id             varchar(32)
                    ,prov_code               varchar(5)
                    ,area_code               varchar(10)
                    ,cust_star_level_code    varchar(20)
                    ,user_lvl_code           varchar(3)
                    ,user_type_code          varchar(5)
                    ,real_called_num         varchar(20)
                    ,service_type            varchar(20)
                    ,auto_biz_type_name      varchar(10)
                    ,ivr_node_level_id       varchar(20)
                    ,ivr_node_id             varchar(20)
                    ,ivr_node_name           varchar(300)
                    ,calling_num             varchar(20)
                   )
                  ON COMMIT PRESERVE ROWS
                  ORDER BY hour_period,half_hour,cust_prov_code,cust_star_level_name,user_brand_code,gl_type,global_type,global_name,tenant_id,platform_id,prov_code,area_code,cust_star_level_code,user_lvl_code,user_type_code,real_called_num,service_type,auto_biz_type_name,ivr_node_level_id,ivr_node_id,ivr_node_name
                  SEGMENTED BY hash(calling_num) ALL NODES
        '''%vars())
    VerticaExe(verticasql,name,conn,dates,taskPosition)


    taskPosition="ivr汇总取当日数据1"
    verticasql = []
    verticasql.append('''
        insert /*+ direct */into  tb_dm_ct_cti_ivr_query_handle_day_tmp0  
               (
                hour_period            ,--小时
                half_hour              ,--半小时时段
                cust_prov_code         ,--客户归属省份代码
                cust_star_level_name   ,--客户星级名称
                user_brand_code        ,--用户品牌
                gl_type                ,--是否全球通用户
                global_type            ,--全球通类型编码
                global_name            ,--全球通类型名称
                tenant_id              ,--租户ID
                platform_id            ,--平台ID
                prov_code                    ,--省份
                area_code                    ,--用户地市
                cust_star_level_code         ,--客户星级代码
                user_lvl_code                ,--用户级别代码
                user_type_code               ,--用户类型代码
                real_called_num              ,--接入码
                service_type                 ,--服务类型
                auto_biz_type_name           ,--自动业务类型名称
                ivr_node_level_id            ,--节点层级
                ivr_node_id                  ,--节点编码
                ivr_node_name                ,--节点名称
                calling_num
               )
        select
               a.hour_period            ,--小时
               a.half_hour              ,--半小时时段
               a.cust_prov_code         ,--客户归属省份代码
               a.cust_star_level_name   ,--客户星级名称
               a.user_brand_code        ,--用户品牌
               a.gl_type                ,--是否全球通用户
               a.global_type            ,--全球通类型编码
               a.global_name            ,--全球通类型名称
               a.tenant_id              ,--租户ID
               a.platform_id            ,--平台ID
               a.prov_code                 ,--话务归属省份
               a.city_id                 ,--用户地市
               a.cust_star_level_code      ,--客户星级代码
               a.user_lvl_cd               ,--用户级别代码
               a.user_type_cd              ,--用户类型代码
               a.real_called_num           ,--接入码
               a.service_type              ,--服务类型
               a.auto_biz_type_name        ,--自动业务类型名称
               case when length(a.ivr_node_id)=2  then '首层'
                    when length(a.ivr_node_id)=3  then '二层'
                    when length(a.ivr_node_id)=4  then '三层'
                    when length(a.ivr_node_id)=5  then '四层'
                    when length(a.ivr_node_id)=6  then '五层'
                    when length(a.ivr_node_id)=7  then '六层'
                    when length(a.ivr_node_id)=8  then '七层'
                    when length(a.ivr_node_id)=9  then '八层'
                    when length(a.ivr_node_id)=10 then '九层'
                    else '其他' end ivr_node_level_id,--节点层级
               a.ivr_node_id            ,--节点编码
               a.auto_biz_nm    ivr_node_name,--节点名称
               a.calling_num
         from  csapdws.tb_dws_ct_cti_ivr_query_handle_list_day a
         where a.statis_date >= '%(ARG_OPTIME_MON01)s' and a.statis_date <= '%(ARG_OPTIME)s'
    ''' % vars() )
    VerticaExe(verticasql, name,conn,dates,taskPosition)



    taskPosition="ivr汇总取当日数据2"
    verticasql = []
    verticasql.append('''
        insert /*+ direct */into  csapdm.tb_dm_ct_cti_ivr_query_handle_day_tmp
               (
               statis_month                 ,--统计月份
               statis_date                  ,--统计日期
               statis_hour                  ,--统计时段
               --------------add column------------------
               hour_period            ,--小时
               half_hour              ,--半小时时段
               cust_prov_code         ,--客户归属省份代码
               cust_star_level_name   ,--客户星级名称
               user_brand_code        ,--用户品牌
               gl_type                ,--是否全球通用户
               global_type            ,--全球通类型编码
               global_name            ,--全球通类型名称
               tenant_id              ,--租户ID
               platform_id            ,--平台ID
               -------------add column-------------------
               prov_code                    ,--省份
               area_code                    ,--用户地市
               cust_star_level_code         ,--客户星级代码
               user_lvl_code                ,--用户级别代码
               user_type_code               ,--用户类型代码
               real_called_num              ,--接入码
               service_type                 ,--服务类型
               auto_biz_type_name           ,--自动业务类型名称
               ivr_node_level_id            ,--节点层级
               ivr_node_id                  ,--节点编码
               ivr_node_name                ,--节点名称
               ivr_req_cust_num              --自助业务请求客户数
               )
        select
               '202103'      ,--统计月份
               '20210322'            ,--统计日期
               'dtal'       ,--统计时段
                a.hour_period            ,--小时
                a.half_hour              ,--半小时时段
                a.cust_prov_code         ,--客户归属省份代码
                a.cust_star_level_name   ,--客户星级名称
                a.user_brand_code        ,--用户品牌
                a.gl_type                ,--是否全球通用户
                a.global_type            ,--全球通类型编码
                a.global_name            ,--全球通类型名称
                a.tenant_id              ,--租户ID
                a.platform_id            ,--平台ID
                a.prov_code                    ,--省份
                a.area_code                    ,--用户地市
                a.cust_star_level_code         ,--客户星级代码
                a.user_lvl_code                ,--用户级别代码
                a.user_type_code               ,--用户类型代码
                a.real_called_num              ,--接入码
                a.service_type                 ,--服务类型
                a.auto_biz_type_name           ,--自动业务类型名称
                a.ivr_node_level_id            ,--节点层级
                a.ivr_node_id                  ,--节点编码
                a.ivr_node_name                ,--节点名称
                count(distinct a.calling_num)   ivr_get_cust_num--IVR按键客户数
         from  tb_dm_ct_cti_ivr_query_handle_day_tmp0 a
         group by 
                a.hour_period            ,--小时
                a.half_hour              ,--半小时时段
                a.cust_prov_code         ,--客户归属省份代码
                a.cust_star_level_name   ,--客户星级名称
                a.user_brand_code        ,--用户品牌
                a.gl_type                ,--是否全球通用户
                a.global_type            ,--全球通类型编码
                a.global_name            ,--全球通类型名称
                a.tenant_id              ,--租户ID
                a.platform_id            ,--平台ID
                a.prov_code                    ,--省份
                a.area_code                    ,--用户地市
                a.cust_star_level_code         ,--客户星级代码
                a.user_lvl_code                ,--用户级别代码
                a.user_type_code               ,--用户类型代码
                a.real_called_num              ,--接入码
                a.service_type                 ,--服务类型
                a.auto_biz_type_name           ,--自动业务类型名称
                a.ivr_node_level_id            ,--节点层级
                a.ivr_node_id                  ,--节点编码
                a.ivr_node_name
    ''' % vars() )
    VerticaExe(verticasql, name,conn,dates,taskPosition)

    if ARG_OPTIME<>ARG_OPTIME_MON01:
        taskPosition="ivr汇总取昨日累计数据"
        verticasql = []
        verticasql.append('''
            insert /*+ direct */into  csapdm.tb_dm_ct_cti_ivr_query_handle_day_tmp
                   (
                   statis_month                 ,--统计月份
                   statis_date                  ,--统计日期
                   statis_hour                  ,--统计时段
                   --------------add column------------------
                   hour_period            ,--小时
                   half_hour              ,--半小时时段
                   cust_prov_code         ,--客户归属省份代码
                   cust_star_level_name   ,--客户星级名称
                   user_brand_code        ,--用户品牌
                   gl_type                ,--是否全球通用户
                   global_type            ,--全球通类型编码
                   global_name            ,--全球通类型名称
                   tenant_id              ,--租户ID
                   platform_id            ,--平台ID
                   -------------add column-------------------
                   prov_code                    ,--省份
                   area_code                    ,--用户地市
                   cust_star_level_code         ,--客户星级代码
                   user_lvl_code                ,--用户级别代码
                   user_type_code               ,--用户类型代码
                   real_called_num              ,--接入码
                   service_type                 ,--服务类型
                   auto_biz_type_name           ,--自动业务类型名称
                   ivr_node_level_id            ,--节点层级
                   ivr_node_id                  ,--节点编码
                   ivr_node_name                ,--节点名称
                   ivr_req_cust_num             ,--自助业务请求客户数
                   ivr_req_num                  ,--自助业务请求量
                   ivr_succ_num                 ,--自助业务请求成功量
                   ivr_fail_num                 ,--自助业务请求失败量
                   ivr_ren_num                  ,--自助业务请求放弃量
                   ivr_repeat_num               ,--自助业务请求重听量
                   ivr_hang_up_num              ,--自助业务节点挂机量
                   back_pre_menu_node_num       ,--返回上级菜单量
                   back_main_menu_node_num      ,--返回主菜单量
                   ivr_query_score_num          ,--自助积分查询量
                   ivr_query_callfee_num        ,--自助话费查询量
                   ivr_query_score_succ_num     ,--自助积分查询成功量
                   ivr_query_callfee_succ_num   ,--自助话费查询成功量
                   sms_send_num                 ,--短信发送量
                   sms_send_succ_num             --短信发送成功量
                   )
            select
                   '%(ARG_OPTIME_MONTH)s'      ,--统计月份
                   '%(ARG_OPTIME)s'            ,--统计日期
                   'dtal'       ,--统计时段
                   --------------add column------------------
                   a.hour_period            ,--小时
                   a.half_hour              ,--半小时时段
                   a.cust_prov_code         ,--客户归属省份代码
                   a.cust_star_level_name   ,--客户星级名称
                   a.user_brand_code        ,--用户品牌
                   a.gl_type                ,--是否全球通用户
                   a.global_type            ,--全球通类型编码
                   a.global_name            ,--全球通类型名称
                   a.tenant_id              ,--租户ID
                   a.platform_id            ,--平台ID
                   -------------add column-------------------
                   a.prov_code                    ,--省份
                   a.area_code                    ,--用户地市
                   a.cust_star_level_code         ,--客户星级代码
                   a.user_lvl_code                ,--用户级别代码
                   a.user_type_code               ,--用户类型代码
                   a.real_called_num              ,--接入码
                   a.service_type                 ,--服务类型
                   a.auto_biz_type_name           ,--自动业务类型名称
                   a.ivr_node_level_id            ,--节点层级
                   a.ivr_node_id                  ,--节点编码
                   a.ivr_node_name                ,--节点名称
                   0 ivr_req_cust_num             ,--自助业务请求客户数
                   a.ivr_req_num                  ,--自助业务请求量
                   a.ivr_succ_num                 ,--自助业务请求成功量
                   a.ivr_fail_num                 ,--自助业务请求失败量
                   a.ivr_ren_num                  ,--自助业务请求放弃量
                   a.ivr_repeat_num               ,--自助业务请求重听量
                   a.ivr_hang_up_num              ,--自助业务节点挂机量
                   a.back_pre_menu_node_num       ,--返回上级菜单量
                   a.back_main_menu_node_num      ,--返回主菜单量
                   a.ivr_query_score_num          ,--自助积分查询量
                   a.ivr_query_callfee_num        ,--自助话费查询量
                   a.ivr_query_score_succ_num     ,--自助积分查询成功量
                   a.ivr_query_callfee_succ_num   ,--自助话费查询成功量
                   a.sms_send_num                 ,--短信发送量
                   a.sms_send_succ_num             --短信发送成功量
             from  csapdm.tb_dm_ct_cti_ivr_query_handle_dtal a
             where a.statis_date='%(ARG_OPTIME_LASTDAY)s'
        ''' % vars() )
        VerticaExe(verticasql, name,conn,dates,taskPosition)

    taskPosition="ivr按键汇总日累计"
    verticasql = []
    verticasql.append('''
        insert /*+ direct */into  csapdm.tb_dm_ct_cti_ivr_query_handle_dtal
               (
               statis_month                 ,--统计月份
               statis_date                  ,--统计日期
               --------------add column------------------
               hour_period            ,--小时
               half_hour              ,--半小时时段
               cust_prov_code         ,--客户归属省份代码
               cust_star_level_name   ,--客户星级名称
               user_brand_code        ,--用户品牌
               gl_type                ,--是否全球通用户
               global_type            ,--全球通类型编码
               global_name            ,--全球通类型名称
               tenant_id              ,--租户ID
               platform_id            ,--平台ID
               -------------add column-------------------
               prov_code                    ,--省份
               area_code                    ,--用户地市
               cust_star_level_code         ,--客户星级代码
               user_lvl_code                ,--用户级别代码
               user_type_code               ,--用户类型代码
               real_called_num              ,--接入码
               service_type                 ,--服务类型
               auto_biz_type_name           ,--自动业务类型名称
               ivr_node_level_id            ,--节点层级
               ivr_node_id                  ,--节点编码
               ivr_node_name                ,--节点名称
               ivr_req_cust_num             ,--自助业务请求客户数
               ivr_req_num                  ,--自助业务请求量
               ivr_succ_num                 ,--自助业务请求成功量
               ivr_fail_num                 ,--自助业务请求失败量
               ivr_ren_num                  ,--自助业务请求放弃量
               ivr_repeat_num               ,--自助业务请求重听量
               ivr_hang_up_num              ,--自助业务节点挂机量
               back_pre_menu_node_num       ,--返回上级菜单量
               back_main_menu_node_num      ,--返回主菜单量
               ivr_query_score_num          ,--自助积分查询量
               ivr_query_callfee_num        ,--自助话费查询量
               ivr_query_score_succ_num     ,--自助积分查询成功量
               ivr_query_callfee_succ_num   ,--自助话费查询成功量
               sms_send_num                 ,--短信发送量
               sms_send_succ_num             --短信发送成功量
               )
        select
               '%(ARG_OPTIME_MONTH)s'      ,--统计月份
               '%(ARG_OPTIME)s'            ,--统计日期
               --------------add column------------------
               a.hour_period            ,--小时
               a.half_hour              ,--半小时时段
               a.cust_prov_code         ,--客户归属省份代码
               a.cust_star_level_name   ,--客户星级名称
               a.user_brand_code        ,--用户品牌
               a.gl_type                ,--是否全球通用户
               a.global_type            ,--全球通类型编码
               a.global_name            ,--全球通类型名称
               a.tenant_id              ,--租户ID
               a.platform_id            ,--平台ID
               -------------add column-------------------
               a.prov_code                    ,--省份
               a.area_code                    ,--用户地市
               a.cust_star_level_code         ,--客户星级代码
               a.user_lvl_code                ,--用户级别代码
               a.user_type_code               ,--用户类型代码
               a.real_called_num              ,--接入码
               a.service_type                 ,--服务类型
               a.auto_biz_type_name           ,--自动业务类型名称
               a.ivr_node_level_id            ,--节点层级
               a.ivr_node_id                  ,--节点编码
               a.ivr_node_name                ,--节点名称
               sum(case when a.statis_hour='dtal' then a.ivr_req_cust_num else 0 end),--自助业务请求客户数
               sum(nvl(a.ivr_req_num               ,0)),--自助业务请求量
               sum(nvl(a.ivr_succ_num              ,0)),--自助业务请求成功量
               sum(nvl(a.ivr_fail_num              ,0)),--自助业务请求失败量
               sum(nvl(a.ivr_ren_num               ,0)),--自助业务请求放弃量
               sum(nvl(a.ivr_repeat_num            ,0)),--自助业务请求重听量
               sum(nvl(a.ivr_hang_up_num           ,0)),--自助业务节点挂机量
               sum(nvl(a.back_pre_menu_node_num    ,0)),--返回上级菜单量
               sum(nvl(a.back_main_menu_node_num   ,0)),--返回主菜单量
               sum(nvl(a.ivr_query_score_num       ,0)),--自助积分查询量
               sum(nvl(a.ivr_query_callfee_num     ,0)),--自助话费查询量
               sum(nvl(a.ivr_query_score_succ_num  ,0)),--自助积分查询成功量
               sum(nvl(a.ivr_query_callfee_succ_num,0)),--自助话费查询成功量
               sum(nvl(a.sms_send_num              ,0)),--短信发送量
               sum(nvl(a.sms_send_succ_num         ,0)) --短信发送成功量
         from  csapdm.tb_dm_ct_cti_ivr_query_handle_day_tmp a
         group by 
               a.hour_period            ,--小时
               a.half_hour              ,--半小时时段
               a.cust_prov_code         ,--客户归属省份代码
               a.cust_star_level_name   ,--客户星级名称
               a.user_brand_code        ,--用户品牌
               a.gl_type                ,--是否全球通用户
               a.global_type            ,--全球通类型编码
               a.global_name            ,--全球通类型名称
               a.tenant_id              ,--租户ID
               a.platform_id            ,--平台ID
               a.prov_code                    ,--省份
               a.area_code                    ,--用户地市
               a.cust_star_level_code         ,--客户星级代码
               a.user_lvl_code                ,--用户级别代码
               a.user_type_code               ,--用户类型代码
               a.real_called_num              ,--接入码
               a.service_type                 ,--服务类型
               a.auto_biz_type_name           ,--自动业务类型名称
               a.ivr_node_level_id            ,--节点层级
               a.ivr_node_id                  ,--节点编码
               a.ivr_node_name                 --节点名称
    ''' % vars() )
    VerticaExe(verticasql, name,conn,dates,taskPosition)

    #**********************************
    #清空目标表
    #**********************************
    taskPosition="清空Vertica目标表数据day"
    verticasql = []
    verticasql.append('''select drop_partition('csapdm.tb_dm_ct_cti_ivr_query_handle_day22222222', '%(ARG_OPTIME)s')'''% vars())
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
