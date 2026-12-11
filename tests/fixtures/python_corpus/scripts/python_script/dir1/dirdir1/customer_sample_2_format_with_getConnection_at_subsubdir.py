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
    source_xxx="abc.def"
    source_yyy='abc.def'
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


    taskPosition="生成结果表"
    verticasql = []
    verticasql.append('''
        CREATE TABLE csaprp.tb_rp_ct_86hl_index_period_hour_day_tmp
            (
                statis_hour varchar(30),
                prov_code varchar(5),
                system_req_num int,
                system_get_num int,
                agent_req_num int,
                agent_get_num int,
                agent_call_num int,
                talk_duration int,
                agent_eff_call_num int,
                once_solved_count int,
                agent_get_num_10s int,
                agent_get_num_15s int,
                agent_get_num_20s int,
                agent_get_num_30s int,
                agent_get_num_40s int,
                agent_get_num_60s int,
                ack_duration int,
                comment_count int,
                satisfy_count int,
                hang_satisfy_rate numeric(19,2),
                not_satisfy_count int,
                out_get_num int,
                out_ack_duration int,
                out_call_duration int,
                out_call_num int,
                agent_req_num_no int,
                system_req_num_no_speed int
            );
         ''' % vars() )

    VerticaExe(verticasql, name,verticaRP,dates,taskPosition)

    taskPosition="生成结果表"
    verticasql = []
    verticasql.append('''
        INSERT INTO csapdws.tb_dws_ct_vona_call_day 
        (statis_date,belong_prov_code,belong_area_code,level_id,brand_id,phone_num,hour_id
         ,prov_code,area_code,intr_id,ext_id,ext_type,ext_name,call_id,call_dst_id,call_dur_seconds
         ,call_start_time,call_end_time,panoramic_wav,ab_plan,ab_version,ab_test,if_sj,num_zjhcs
         ,num_ysjh,num_csjh,num_jsjh,num_busi,num_jkdy,num_jkdycg,if_satisfy_sms_send
         ,if_vaild_satisfy_reply,if_vaild_reply,if_my,if_bmy,reply_content,if_unsatisfy_sms_send
         ,if_vaild_unsatisfy_reply,unsatisfy_reason,if_voice,if_first_trans,if_last_timeout,if_last_nomatch)
        SELECT max(a.statis_date) statis_date,
               max(a.belong_prov_code) belong_prov_code,
               max(a.belong_area_code) belong_area_code,
               max(a.level_id) level_id,
               max(a.brand_id) brand_id,
               max(a.phone_num) phone_num,
               max(a.hour_id) hour_id,
               max(a.prov_code) prov_code,
               max(a.area_code) area_code,
               max(a.intr_id) intr_id,
               max(a.ext_id) ext_id,
               max(a.ext_type) ext_type,
               max(a.ext_name) ext_name,
               a.call_id call_id,
               max(a.call_dst_id) call_dst_id,
               max(a.call_dur_seconds) call_dur_seconds,
               max(a.call_start_time) call_start_time,
               max(a.call_end_time) call_end_time,
               max(a.panoramic_wav) panoramic_wav,
               max(a.ab_plan) ab_plan,
               max(a.ab_version) ab_version,
               max(a.ab_test) ab_test,
               max(a.if_sj) if_sj,
               nvl(count(1),0) num_zjhcs,
               nvl(sum(a.if_voice),0)num_ysjh,
               nvl(sum(a.if_timeout),0)num_csjh,
               nvl(sum(a.if_nomatch),0)num_jsjh,
               nvl(count(a.busi_id),0)num_busi,
               nvl(sum(a.interface_cnt),0)num_jkdy,
               nvl(sum(a.interface_success_cnt),0)num_jkdycg,
               max(a.if_satisfy_sms_send)if_satisfy_sms_send,
               max(a.if_vaild_satisfy_reply)if_vaild_satisfy_reply,
               max(a.if_vaild_reply)if_vaild_reply,
               max(a.if_my)if_my,
               max(a.if_bmy)if_bmy,
               max(a.reply_content)reply_content,
               max(a.if_unsatisfy_sms_send)if_unsatisfy_sms_send,
               max(a.if_vaild_unsatisfy_reply)if_vaild_unsatisfy_reply,
               max(a.unsatisfy_reason)unsatisfy_reason,
               max(a.if_voice) if_voice
               ,max(a.if_first_trans) as if_first_trans
               ,max(case when a.if_timeout ='1' and a.rn = 1 then 1 else 0 end) as if_last_timeout  --是否最后一次交互超时交互
               ,max(case when a.if_nomatch ='1' and a.rn = 1 then 1 else 0 end) as if_last_nomatch  --是否最后一次交互拒时交互
        FROM (select statis_date,
                     belong_prov_code,
                     belong_area_code,
                     level_id,
                     brand_id,
                     phone_num,
                     hour_id,
                     prov_code,
                     area_code,
                     intr_id,
                     ext_id,
                     ext_type,
                     ext_name,
                     call_id,
                     call_dst_id,
                     call_dur_seconds,
                     call_start_time,
                     call_end_time,
                     panoramic_wav,
                     ab_plan,
                     ab_version,
                     ab_test,
                     if_sj,
                     inter_idx,
                     if_voice,
                     if_timeout,
                     if_nomatch,
                     if_busi,
                     if_yz,
                     flow_result,
                     par_busi_id,
                     par_busi_name,
                     busi_cengji_id,
                     busi_id,
                     busi_name,
                     busi_jk_type,
                     if_busi_success,
                     interface_cnt,
                     interface_success_cnt,
                     if_satisfy_sms_send,
                     if_vaild_satisfy_reply,
                     if_vaild_reply,
                     if_my,
                     if_bmy,
                     reply_content,
                     if_unsatisfy_sms_send,
                     if_vaild_unsatisfy_reply,
                     unsatisfy_reason,
                     if_busi_result_send,
                     if_handle_busi_succes,
                     inter_no,
                     rec_text,
                     if_busi_arrv,
                     if_first_trans,
                     if_handle_busi
                     ,row_number()over(partition by a.call_id order by a.inter_idx desc) as rn 
               from csapdws.tb_dws_ct_vona_commu_day a
              WHERE a.statis_date = '%(ARG_OPTIME_3HDAY)s') a
        GROUP BY call_id;
                 ''' % vars() )
    VerticaExe(verticasql, name,verticaRP,dates,taskPosition)


    verticasql ='''select 1 from %(source_xxx)s where statis_date = '%(ARG_OPTIME)s' limit 1'''% vars()
    verticasql ='''select 1 from %(source_xxx)s(statis_year,xx) where statis_date = '%(ARG_OPTIME)s' limit 1'''% vars()
    verticasql ='''select 1 from %(source_yyy)s(statis_year,xx) where statis_date = '%(ARG_OPTIME)s' limit 1'''% vars()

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
