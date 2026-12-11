#!/usr/bin/python
# -*-coding:utf-8 -*-
#*******************************************************************************************
# **  文件名称:sp_dws_ct_vona_call_day.py
# **  功能描述:语音导航call模型(交互)
# **  输入表: csapdws.tb_dws_ct_vona_commu_day  交互明细
# **  中间表: 
# **  输出表: csapdws.tb_dws_ct_vona_call_day
# **  创建者: 何蒙召
# **  联系电话: 15738355708
# **  创建日期: 2018/03/08
# **  修改日期:20180712
# **  修改人 :李青
# **  修改内容:该表为日分区表，清空表数据方式由delete改为drop_partition
# **  修改日期:20200731
# **  修改人 :祝佰慧
# **  修改内容:新增是否首轮转人工标识
# **  修改日期:20201213
# **  修改人 :朱乐
# **  修改内容:新增if_last_timeout,if_last_nomatch指标
# ** ---------------------------------------------------------------------------------------
# **
# ** ---------------------------------------------------------------------------------------
# **
# **  程序调用格式:python sp_dws_ct_vona_call_day.py 20180308
# **
#********************************************************************************************
# **  Copyright(c) 2018 中移在线, Inc.
# **  All Rights Reserved.
#********************************************************************************************
import sys
from  pythonFunctions import *
from  vPythonFunctions  import *
from  vpythonFunctionscheck  import *

#**********************************
#获得输入参数
#**********************************

name = sys.argv[0][sys.argv[0].rfind(os.sep)+1:].replace('.py','')
dates=sys.argv[1]
taskPosition=""
try:
    #**********************************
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
    ARG_OPTIME_ISO            = dicts['ARG_OPTIME_ISO']               #获得yyyy-mm-dd格式的数据日期
    ARG_OPTIME_YEAR           = dicts['ARG_OPTIME_YEAR']              #获得yyyy格式的数据日期
    ARG_OPTIME_MONTH          = dicts['ARG_OPTIME_MONTH']             #获得yyyymm格式的数据日期
    ARG_OPTIME_MONTH01        = dicts['ARG_OPTIME_MONTH01']           #获得传入的数据日期的当年第1个月yyyy-mm格式的数据日期
    ARG_OPTIME_MONTH12        = dicts['ARG_OPTIME_MONTH12']           #获得传入的数据日期的当年第12个月yyyy-mm格式的数据日期
    ARG_OPTIME_HOUR           = dicts['ARG_OPTIME_HOUR']              #获得yyyymmddhh格式的数据日期
    ARG_OPTIME_HOUR_STD       = dicts['ARG_OPTIME_HOUR_STD']          #获得hh格式的数据日期
    ARG_OPTIME_DAY            = dicts['ARG_OPTIME_DAY']               #获得dd格式的数据日期
    ARG_OPTIME_THISMON        = dicts['ARG_OPTIME_THISMON']           #获得mm格式的数据日期
    ARG_OPTIME_NEXT1DAY       = dicts['ARG_OPTIME_NEXT1DAY']          #获得传入的数据日期的后一天yyyy-mm-dd格式的数据日
    ARG_OPTIME_LASTDAY        = dicts['ARG_OPTIME_LASTDAY']           #获得传入的数据日期的前一天yyyymmdd格式的数据日期
    ARG_OPTIME_LASTDAY_ISO    = dicts['ARG_OPTIME_LASTDAY_ISO']       #获得传入的数据日期的前一天yyyy-mm-dd格式的数据日期
    ARG_OPTIME_LAST7DAY       = dicts['ARG_OPTIME_LAST7DAY']          #获得传入的数据日期的前七天yyyymmdd格式的数据日期
    ARG_OPTIME_LAST7DAY_ISO   = dicts['ARG_OPTIME_LAST7DAY_ISO']      #获得传入的数据日期的前七天yyyy-mm-dd格式的数据日期
    ARG_OPTIME_LAST30DAY      = dicts['ARG_OPTIME_LAST30DAY']         #获得传入的数据日期的前三十天yyyymmdd格式的数据日期
    ARG_OPTIME_LAST30DAY_ISO  = dicts['ARG_OPTIME_LAST30DAY_ISO']     #获得传入的数据日期的前三十天yyyy-mm-dd格式的数据日期
    ARG_OPTIME_LASTMON        = dicts['ARG_OPTIME_LASTMON']           #获得传入的数据日期的上月同期日期yyyymmdd格式的数据日期
    ARG_OPTIME_LASTMON_ISO    = dicts['ARG_OPTIME_LASTMON_ISO']       #获得传入的数据日期的上月同期日期yyyy-mm-dd格式的数据日期
    ARG_OPTIME_LAST2MON       = dicts['ARG_OPTIME_LAST2MON']          #获得传入的数据日期的上2月同期日期yyyymmdd格式的数据日期
    ARG_OPTIME_LAST2MON_ISO   = dicts['ARG_OPTIME_LAST2MON_ISO']      #获得传入的数据日期的上2月同期日期yyyy-mm-dd格式的数据日期
    ARG_OPTIME_LAST3MON       = dicts['ARG_OPTIME_LAST3MON']          #获得传入的数据日期的上3月同期日期yyyymmdd格式的数据日期
    ARG_OPTIME_LAST3MON_ISO   = dicts['ARG_OPTIME_LAST3MON_ISO']      #获得传入的数据日期的上3月同期日期yyyy-mm-dd格式的数据日期
    ARG_OPTIME_LASTYEAR       = dicts['ARG_OPTIME_LASTYEAR']          #获得传入的数据日期的去年同期日期yyyymmdd格式的数据日期
    ARG_OPTIME_LASTYEAR_ISO   = dicts['ARG_OPTIME_LASTYEAR_ISO']      #获得传入的数据日期的去年同期日期yyyy-mm-dd格式的数据日期
    ARG_OPTIME_YEAR01         = dicts['ARG_OPTIME_YEAR01']            #获得传入的数据日期的当年第一天日期yyyymmdd格式的数据日期
    ARG_OPTIME_YEAR01_ISO     = dicts['ARG_OPTIME_YEAR01_ISO']        #获得传入的数据日期的当年第一天日期yyyy-mm-dd格式的数据日期
    ARG_OPTIME_YEAR12         = dicts['ARG_OPTIME_YEAR12']            #获得传入的数据日期的当年最后一天日期yyyymmdd格式的数据日期
    ARG_OPTIME_YEAR12_ISO     = dicts['ARG_OPTIME_YEAR12_ISO']        #获得传入的数据日期的当年最后一天日期yyyy-mm-dd格式的数据日期
    ARG_OPTIME_MON01          = dicts['ARG_OPTIME_MON01']             #获得传入的数据日期的本月第一天日期yyyymmdd格式的数据日期
    ARG_OPTIME_MON01_ISO      = dicts['ARG_OPTIME_MON01_ISO']         #获得传入的数据日期的本月第一天日期yyyy-mm-dd格式的数据日期
    ARG_OPTIME_LASTMON01      = dicts['ARG_OPTIME_LASTMON01']         #获得传入的数据日期的上月第一天日期yyyymmdd格式的数据日期
    ARG_OPTIME_LASTMON01_ISO  = dicts['ARG_OPTIME_LASTMON01_ISO']     #获得传入的数据日期的上月第一天日期yyyy-mm-dd格式的数据日期
    ARG_OPTIME_MONEND         = dicts['ARG_OPTIME_MONEND']            #获得传入的数据日期的本月最后一天日期yyyymmdd格式的数据日期
    ARG_OPTIME_MONEND_ISO     = dicts['ARG_OPTIME_MONEND_ISO']        #获得传入的数据日期的本月最后一天日期yyyy-mm-dd格式的数据日期
    ARG_OPTIME_LASTMONEND     = dicts['ARG_OPTIME_LASTMONEND']        #获得传入的数据日期的上月最后一天日期yyyymmdd格式的数据日期
    ARG_OPTIME_LASTMONEND_ISO = dicts['ARG_OPTIME_LASTMONEND_ISO']    #获得传入的数据日期的上月最后一天日期yyyy-mm-dd格式的数据日期
    ARG_YESTERDAY = (datetime.date.today() - datetime.timedelta(days=1)).strftime('%Y%m%d')#最新一天(昨天)yyyymmdd 最新一天（系统时间的昨天）

    # 导航定义变量
    ARG_OPTIME_HOUR3 = (datetime.datetime.strptime(ARG_OPTIME_HOUR, "%Y%m%d%H") - datetime.timedelta(hours=3)).strftime('%Y%m%d%H')  # 获得传入的数据日期的三个小时之前的yyyymmddhh格式的数据日期
    ARG_OPTIME_HOUR3_ISO = (datetime.datetime.strptime(ARG_OPTIME_HOUR, "%Y%m%d%H") - datetime.timedelta(hours=3)).strftime('%Y-%m-%d %H')  # 获得传入的数据日期的三个小时之前的yyyy-mm-dd hh格式的数据日期
    ARG_OPTIME_HOUR0 = str(ARG_OPTIME_HOUR3[0:8]+'00')  # 获得传入的数据日期的三个小时之前的日期的零点yyyymmddhh格式的数据日期
    ARG_OPTIME_HOUR0_ISO = str(ARG_OPTIME_HOUR3_ISO[0:10]+' 00')  # 获得传入的数据日期的三个小时之前的日期的零点yyyy-mm-dd hh格式的数据日期
    ARG_OPTIME_NEXTDAY= (datetime.datetime.strptime(ARG_OPTIME, "%Y%m%d")+datetime.timedelta(days=1)).strftime('%Y%m%d') #获得传入的数据日期的后一天yyyymmdd格式
    ARG_OPTIME_3HDAY = ARG_OPTIME_HOUR3[0:8]  # 获得传入的数据日期的三个小时之前的日期的yyyymmdd格式的数据日期
    ARG_OPTIME_3HNEXTDAY =(datetime.datetime.strptime(ARG_OPTIME_3HDAY, "%Y%m%d")+datetime.timedelta(days=1)).strftime('%Y%m%d') # 获得传入的数据日期的三个小时之前的日期的后一天yyyymmdd格式的数据日期
    ARG_OPTIME_HOUR3_MONTH = ARG_OPTIME_HOUR3[0:6]  # 获得传入的数据日期的三个小时之前的日期yyyymm格式的数据日期
    #*************************************************************************************************************
    #SQL体，程序开始处理
    #*************************************************************************************************************
    #**********************************
    #判断数据源是否存在
    #**********************************
    #verticaDW='VerticaDW'
    #verticaDIM='VerticaDIM'
    #verticaRP='VerticaRP'
    verticaRP='VerticaDWS'
    #taskPosition="判断数据源1是否存在"
    #verticasql ='''select 1 from csapdws.tb_dws_ct_vona_commu_day where statis_date = '%(ARG_OPTIME_3HDAY)s'  limit 1'''% vars()
    #query=vQueryExe(verticasql,name,verticaRP,dates,taskPosition)
    #if query is None:
    #    errMsg="tb_dws_ct_vona_commu_day"
    #    vExcept(name,dates,taskPosition,errMsg)

    #**********************************
    #清空临时表
    #**********************************
    #taskPosition="清空Vertica临时表数据1"
    #verticasql = []
    #verticasql.append('''truncate table csapdws.tb_dws_ct_vona_call_1_tmp '''% vars())
    #VerticaExe(verticasql, name, verticaRP, dates,taskPosition)


    #**********************************
    #生成中间表数据
    #**********************************


    #**********************************
    #生成结果表
    #**********************************
    taskPosition="清空Vertica结果表数据"
    verticasql = []
    verticasql.append('''select drop_partition ('csapdws.tb_dws_ct_vona_call_day','%(ARG_OPTIME_3HDAY)s') '''% vars())
    VerticaExe(verticasql, name, verticaRP, dates,taskPosition)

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
    verticasql.append(
        '''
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

    taskPosition="生成结果表"
    verticasql = []
    verticasql.append(
        '''
        INSERT INTO csapdws.tb_dws_ct_vona_call_day 
        (statis_date,belong_prov_code,belong_area_code,if_last_nomatch)
        SELECT max(a.statis_date) statis_date,
               max(a.belong_prov_code) belong_prov_code,
               max(a.belong_area_code) belong_area_code,
                null::varchar as c123,
                null::bigint as c234,
                null::varchar as c345,
               ,max(case when a.if_nomatch ='1' and a.rn = 1 then 1 else 0 end) as if_last_nomatch  --是否最后一次交互拒时交互
        FROM csapdws.tb_dws_ct_vona_commu_day a
              WHERE a.statis_date = '%(ARG_OPTIME_3HDAY)s') a
        GROUP BY call_id;
                 ''' % vars() )
    VerticaExe(verticasql, name,verticaRP,dates,taskPosition)

    verticasql.append(
        '''
        strcat(file_nm using parameters separator = ';') over (partition by rlt_wrkfm_id order by upload_time asc) as file_nm;
        ''' % vars() )

    verticasql.append('''select drop_partition('csapdw.abcefg', '%(ARG_OPTIME)s') '''% vars())
    verticasql.append('''select drop_partition('csapdw.abcefg' , '%(ARG_OPTIME)s') '''% vars())

    verticasql.append('''select drop_partition('csapdw.abcefg' , %(ARG_OPTIME)s) '''% vars())

    verticasql.append('''
         create local temporary table xxxxx
         (            
              prov_code             varchar(6)       --省份编码
              ,skill_id             varchar(30)      --技能队列id
              ,device_type           int   ,  --技能队列名称     
              is_flow_ivr   varchar(60),
              contact_sort2 int,
                )
         ON COMMIT PRESERVE ROWS
         ORDER BY skill_id
         SEGMENTED BY hash(skill_id) ALL NODES
        '''%vars())


    verticasql.append('''
         create local temporary table xxxxx
         (            
              prov_code             varchar(6)       --省份编码
              ,skill_id             varchar(30)      --技能队列id
              ,device_type           int   ,  --技能队列名称     
              is_flow_ivr   varchar(60),
              contact_sort2 int,
                )
         ON COMMIT PRESERVE ROWS
         ORDER BY skill_id
         SEGMENTED BY hash (skill_id) ALL NODES ksafe 1
        '''%vars())

    VerticaExe(verticasql[0], name,verticaRP,dates,taskPosition)

    verticasql.append(''' timestampdiff(day,to_timestamp(entry_time, 'yyyymmdd'), to_timestamp('20231017', 'yyyymmdd')) ''' % vars())

    verticasql.append(''' insert xxx select isnull(c1, '-')
            ,isnull(c2, '-') ''' % vars())

    verticasql.append(''' cast((to_timestamp(a.call_end_time,'yyyyMMddhh24miss')-to_timestamp(a.call_start_time,'yyyyMMddhh24miss')) second as integer)>7200 ''' % vars())

    verticasql.append('''select grouping_id('xxxx') '''% vars())

    verticasql.append(''' datediff(second,to_timestamp(entry_time, 'yyyy-MM-dd HH24:mi:ss'), to_timestamp(entry_time, 'yyyy-MM-dd HH24:mi:ss')) ''' % vars())

    verticasql.append(''' timestampdiff(month,to_timestamp(entry_time, 'yyyyMM'), to_timestamp(entry_time, 'yyyyMM')) ''' % vars())

    verticasql.append(''' timestampadd(mi,30,to_timestamp(entry_time, 'yyyy-mm-dd hh24:00:00')) ''' % vars())

    verticasql.append(''' timestampadd(dd,30,to_timestamp(entry_time, 'yyyy-mm-dd hh24:00:00')) ''' % vars())

    verticasql.append(''' timestampdiff(month,to_timestamp(entry_time, 'yyyyMM'), to_timestamp(entry_time, 'yyyyMM')) ''' % vars())

    verticasql.append(''' timestampdiff(second,to_timestamp(entry_time, 'YYYYMMDDhhmiss'), to_timestamp(entry_time, 'YYYYMMDDhhmiss')) ''' % vars())

    verticasql.append(''' regexp_substr(b.xx, '[^][-]+', 1, 1) ''' % vars())

    verticasql.append(''' regexp_replace(b.xx, '^[0-9]+([.]{1}[0-9]+){0,1}$') ''' % vars())

    verticasql.append(
        '''
        strcat(file_nm using parameters separator ='-->') over (partition by rlt_wrkfm_id order by upload_time asc) as file_nm;
        ''' % vars() )

    verticasql.append(''' select special_flag in (0,2) --??20170804??? ''' % vars())
    verticasql.append(''' select special_flag in (0,2) --??20170804???''' % vars())
    verticasql.append(''' select special_flag in (0,2) --??20170804''' % vars())
    verticasql.append(''' select special_flag in (0,2) --20170804???''' % vars())

    VerticaExe(verticasql, name,verticaRP,dates,taskPosition)

    vQueryAll(verticasql, name,verticaRP,dates,taskPosition)

    verticasql.append('''
         create local temporary table xxxxx
         (            
              prov_code             varchar(6)       --省份编码
              ,skill_id             varchar(30)      --技能队列id
              ,device_type           int   ,  --技能队列名称     
              is_flow_ivr   varchar(60),
              contact_sort2 int,
                )
         ON COMMIT PRESERVE ROWS
         ORDER BY skill_id
         SEGMENTED BY hash( skill_id
            , prov_name
            , staff_type
            ) ALL NODES
        '''%vars())

    verticasql.append(''' cast(a.statis_date as datetime) ''' % vars())

    verticasql.append(''' (to_timestamp(a.call_end_time,'yyyyMMddhh24miss')-to_timestamp(a.call_start_time,'yyyyMMddhh24miss')) second ''' % vars())

    verticasql.append(''' (to_timestamp(max(a.call_end_time)over(partition by x1.c1,x1.c2),'yyyy-MM-dd HH24:mi:ss')-to_timestamp(min(a.call_begin_time)over(partition by x1.c1,x1.c2),'yyyy-MM-dd HH24:mi:ss')) second, ''' % vars())

    verticasql.append(''' minute(to_timestamp(a.call_end_time,'yyyy-mm-dd hh24:mi:ss')) ''' % vars())
    verticasql.append(''' week('20231026') ''' % vars())

    verticasql.append(''' round(sum(isnull(xxx,0)+isnull(yyy,0))/3600, 2) ''' % vars())

    verticasql.append(''' round(sum(IsNull(xxx,0)+isnull(yyy,0))/3600, 2) ''' % vars())

    verticasql.append(''' round(sum(ifnull(xxx,0)+ifnull(yyy,0))/3600, 2) ''' % vars())
    verticasql.append(''' round(sum(IfNull(xxx,0)+IfNull(yyy,0))/3600, 2) ''' % vars())

    verticasql.append(''' total_power::number(20,1) ''' % vars())

    vf_checklognoprov(dates, 'csapdws.tb_dwd_xxx')

    VerticaExe(verticasql, name, 'MySql_csapdmcfg', dates,taskPosition)

    verticasql.append(''' substr(regexp_replace(b.xx, '-| |:'), 1, 10) = '%(ARG_OPTIME_HOUR)s' ''' % vars())
    verticasql.append(''' substr(regexp_replace(b.xx, '-| |:', ''), 1, 10) = '%(ARG_OPTIME_HOUR)s' ''' % vars())
    verticasql.append(''' substr(regexp_replace(b.xx, '-| |:'), 1, 10) = '%(ARG_OPTIME_HOUR)s' ''' % vars())
    verticasql.append(''' substr(regexp_replace(b.xx, '-| |:', ','), 1, 10) = '%(ARG_OPTIME_HOUR)s' ''' % vars())

    verticasql.append(''' select id, strsplit(title_type) over (partition by id) from t1 ''' % vars())

    verticasql.append(''' select id, strsplit(title_type) over (partition by id,
        c2) from t1 ''' % vars())

    verticasql.append(''' select id, strsplit(title_type using parameters separator = ';') over (partition by id) from t1 ''' % vars())

    verticasql.append(''' select id, strsplit(title_type using parameters separator = ';') over (partition by id,
        c2) from t1 ''' % vars())

    verticasql.append(''' select prov_id,
        row_tab,
        strsplit(replace(code, 'zz', ',')) over (partition by prov_id, row_tab) code ''' % vars())

    verticasql.append(''' select a.acpt_time::timestamp>='%(ARG_OPTIME_ISO)s'::timestamp-89 ''' % vars())

    verticasql.append(''' select a.acpt_time::timestamp>='%(ARG_OPTIME_HOUR)s'::timestamp-89 ''' % vars())

    verticasql.append(''' select round(a.agent_no2/a.agent_bo2*100,2.0)::numeric(20,2)) ''' % vars())
    verticasql.append(''' select round(sum(a.agent_no2)/sum(a.agent_bo2)*100,2.0)::numeric(20,2)) ''' % vars())
    verticasql.append(''' select round(x1/x2/3600,2.0)::numeric(20,2)) ''' % vars())
    verticasql.append(''' select round(x1/(x2/3600),2.0)::numeric(20,2)) ''' % vars())

    verticasql.append('''strcat(nvl(file_nm, '无') using parameters separator = ';') over (partition by rlt_wrkfm_id order by upload_time asc) as file_nm;''' % vars() )

    verticasql.append('''strcat(nvl(file_nm, '无') ) over (partition by rlt_wrkfm_id order by upload_time asc) as file_nm;''' % vars() )

    verticasql.append(''' datediff(s,to_timestamp(entry_time, 'yyyy-MM-dd HH24:mi:ss'), to_timestamp(entry_time, 'yyyy-MM-dd HH24:mi:ss')) ''' % vars())

    print verticasql

    verticasql.append('''strcat(nvl(file_nm, '无') using parameters separator = '') over (partition by rlt_wrkfm_id order by upload_time asc) as file_nm;''' % vars() )

    verticasql.append(''' select id, strsplit(answer using parameters separator=',') over (partition by id,c2) answer from t1 ''' % vars())

    verticasql.append(''' a.statis_date as datetime) ''' % vars())
    verticasql.append(''' a.statis_date as datetime, ''' % vars())
    verticasql.append(''' a.statis_date as datetime ''' % vars())

    verticasql.append(''' regexp_not_like(b.xx, '^[0-9]+([.]{1}[0-9]+){0,1}$') ''' % vars())

    verticasql.append(''' getdate() ''' % vars())

    verticasql.append(''' vnid as int) ''' % vars())

    verticasql.append(''' cast(a.vnid as int) ''' % vars())

    verticasql.append(''' datediff(d,to_timestamp(entry_time, 'yyyy-MM-dd HH24:mi:ss'), to_timestamp(entry_time, 'yyyy-MM-dd HH24:mi:ss')) ''' % vars())

    verticasql.append(''' timestampadd(day,30,to_timestamp(entry_time, 'yyyy-mm-dd hh24:00:00')) ''' % vars())

    verticasql.append(''' regexp_count(b.xx, ',') ''' % vars())

    verticasql.append(''' datediff('second',to_timestamp(entry_time, 'yyyy-MM-dd HH24:mi:ss'), to_timestamp(entry_time, 'yyyy-MM-dd HH24:mi:ss')) ''' % vars())

    verticasql.append(''' insert into xxx_use_week(statis_date ''' % vars())

    verticasql.append(''' datediff('d',to_timestamp(entry_time, 'yyyy-MM-dd HH24:mi:ss'), to_timestamp(entry_time, 'yyyy-MM-dd HH24:mi:ss')) ''' % vars())

    taskPosition="生成结果表"
    verticasql = []
    verticasql.append('''
        CREATE TABLE temp_xxx1 as select distinct * from csapXXX.tb_dws_ct_vona_commu_day2_dup_dist_col
            where statis_date='20231211' ;
         ''' % vars() )
    VerticaExe(verticasql, name,verticaRP,dates,taskPosition)

    taskPosition="生成结果表"
    verticasql = []
    verticasql.append('''
        CREATE temporary TABLE temp_xxx2 as select distinct * from csapXXX.tb_dws_ct_vona_commu_day2_dup_dist_col
            where statis_date='20231211' ;
         ''' % vars() )
    VerticaExe(verticasql, name,verticaRP,dates,taskPosition)

    taskPosition="生成结果表"
    verticasql = []
    verticasql.append('''
        CREATE local temporary TABLE temp_xxx3 as select distinct * from csapXXX.tb_dws_ct_vona_commu_day2_dup_dist_col
            where statis_date='20231211' ;
         ''' % vars() )
    VerticaExe(verticasql, name,verticaRP,dates,taskPosition)

    verticasql.append('''select drop_partition ('csapdws.test123tb_dws_ct_vona_call_day','%(ARG_OPTIME_3HDAY)s') '''% vars())

    verticasql_check='''
        select strcat(file_nm using parameters separator = ';') over (partition by rlt_wrkfm_id order by upload_time asc) as file_nm
    '''

    #增加数据稽核

    taskposition="判断全网30秒接通率的稽核值"

    verticasql = ''' select round(xxx, 2)::numeric(10, 2)
        from csapdw.tb_dw_ct_cti_agent_call_list_day a
        where statis_date = '%(ARG_OPTIME)s'
            and prov_code<>'999'
    '''%vars()

    verticasql = ''' select round(xxx, 2)::numeric(10,2)
        from csapdw.tb_dw_ct_cti_agent_call_list_day a
        where statis_date = '%(ARG_OPTIME)s'
            and prov_code<>'999'
    '''%vars()

    query=vQueryExe(verticasql,name,conn,dates,taskPosition)
    if float(query[0]) < 75.00:
        errmsg="全网30秒接通率数据异常"
        vExcept(name,dates,taskPosition,errMsg)

    if query is None:
        print('aaaa')
    else:
        print('bbb')

    if query_2 is None:
        print('aaaa')
    else:
        print('bbb')

    if query_2 is  None:
        print('aaaa')
    else:
        print('bbb')

    if query  is None:
        print('aaaa')
    else:
        print('bbb')

    if query  is  None:
        print('aaaa')
    else:
        print('bbb')

    # plain text
    verticasql.append('''regexp_replace(crt_time, '-', '') cnt_dt '''% vars())

    verticasql.append('''regexp_replace(a1.crt_time, '-', '') cnt_dt '''% vars())

    verticasql.append('''regexp_replace(regexp_replace(a1.crt_time, '-', ''), ':', '') '''% vars())

    # regular exp
    verticasql.append('''regexp_replace(crt_time, '-| |:', '') cnt_dt '''% vars())
    verticasql.append('''regexp_replace(b.crt_time, '-| |:', '') cnt_dt '''% vars())
    verticasql.append('''regexp_replace(regexp_replace(b.crt_time, '-| |:', ''), '-', '') '''% vars())

    # complex one
    verticasql.append('''regexp_replace(substr(crt_time,1,10), '-', '') cnt_dt '''% vars())
    verticasql.append('''regexp_replace(crt_time, '-', '', 1) cnt_dt '''% vars())


    #**********************************
    #清空临时表
    #**********************************

    #taskPosition="清空Vertica临时表数据1"
    #verticasql = []
    #verticasql.append('''truncate table csapdws.tb_dws_ct_vona_call_1_tmp '''% vars())
    #VerticaExe(verticasql, name, verticaRP, dates,taskPosition)

    #**********************************
    #程序运行结束，释放对程序的加锁
    #**********************************
    vEnd(name,dates)
except Exception,e:
    VerticaExe(verticasql, name, 'MySql_csapdmcfg', dates,taskPosition)
    vExcept(name,dates,taskPosition,e)


