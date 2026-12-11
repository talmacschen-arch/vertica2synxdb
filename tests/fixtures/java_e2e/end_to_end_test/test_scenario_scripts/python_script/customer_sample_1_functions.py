#!/usr/bin/python

#********************************************************************************************
# **  All Rights Reserved.
#********************************************************************************************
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

    # test: different format

    verticasql =''' select x.device_type = 1 from abcd ''' % vars()

    verticasql =''' 
        select x.device_type = 1 from abcd 
        ''' % vars()

    verticasql.append('''select x.device_type = 1 from abcd ''' % vars())

    verticasql.append('''
        select x.device_type = 1 from abcd 
        ''' % vars())

    verticasql.append('''
        select talk_duration/1000 from tableXXX ;
        ''' % vars())


    # test: lead, lag

    verticasql.append('''
         create local temporary table tb_rp_ct_86hl_10086_skill_monitor_day_1_tmp
         (            
              prov_code             varchar(6)       --省份编码
              ,skill_id             varchar(30)      --技能队列id
              ,skill_name           varchar(255)     --技能队列名称
              ,skill_type           varchar(1)       --技能队列类型(0 普通队列,1 专席)
              ,cc_id                varchar(50)      --通信云租户编码
              ,vdn_id               int              --VDN编号
              ,special_agent_type   varchar(40)      --专席队列类型
              ,special_agent_name   varchar(300)     --专席队列类型名称
              ,commun_type          varchar (60)     --通信类型
              ,channel_type         varchar(60)      --通道类型
              ,cms_skill_type       varchar(60)      --技能类型   
              ,is_staff             varchar(60)      --技能类型   
              ,is_num               int
                )
         ON COMMIT PRESERVE ROWS
         ORDER BY skill_id
         ''' % vars()

    verticasql =''' select lead(is_staff, 8, 0) from csaprp.tb_rp_ct_86hl_10086_skill_monitor_day
                   lead(is_num,8,0) where statis_date = '%(ARG_OPTIME)s'
                        where a.device_type = 1 and a.device_type=1 then 1 ''' % vars()

    verticasql =''' select lag(is_staff, 6, 7) from csaprp.tb_rp_ct_86hl_10086_skill_monitor_day
                   lag(is_num,8,0) where statis_date = '%(ARG_OPTIME)s'
                        where a.device_type = 1 and a.device_type=1 then 1 ''' % vars()

    verticasql =''' select lead(is_staffzzz, 6, 7) from csaprp.tb_rp_ct_86hl_10086_skill_monitor_day
                   lead(is_num,8,0) where statis_date = '%(ARG_OPTIME)s'
                        where a.device_type = 1 and a.device_type=1 then 1 ''' % vars()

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
         create table tb_rp_ct_86hl_10086_skill_monitor_day_3
         (            
              prov_code             varchar(6)       --省份编码
              ,skill_id             varchar(30)      --技能队列id
              ,device_type           int   ,  --技能队列名称     
              is_flow_ivr   varchar(60),
              contact_sort2 int,
                )
          SEGMENTED BY hash(skill_id) ALL NODES
        '''%vars())

    verticasql =''' select and (lead(is_flow_ivr,7,0)over(partition by gcid) or lead(contact_sort2,1,0)over(partition by gcid or lead(is_flow_ivr,7,0)over(partition by gcid) from csaprp.tb_rp_ct_86hl_10086_skill_monitor_day
                   where statis_date = '%(ARG_OPTIME)s'
                        where a.device_type = 1 and a.device_type=1 then 1 ''' % vars()


    # test: x/1000

    verticasql.append('''select talk_duration/1000 from tableXXX ''' % vars())

    # test: 25 python

    verticasql.append('''    strcat(to_char(staff_name)) over(partition by a.wrkfm_id) as staff_name  ''' % vars())

    verticasql.append(''' null as wrkfm_show_swftno ''' % vars())

    verticasql.append(''' else cast((to_timestamp(a.call_end_time,'yyyy-mm-dd hh:mi:ss')-to_timestamp(a.call_start_time,'yyyy-mm-dd hh:mi:ss')) second as int) ''' % vars())

    verticasql.append(''' else cast((to_timestamp(a.call_end_time,'yyyy-mm-dd hh:mi:ss')-to_timestamp(a.call_start_time,'yyyy-mm-dd hh:mi:ss')) second as integer) ''' % vars())

    verticasql.append(''' (to_timestamp(a.call_end_time,'yyyy-mm-dd hh:mi:ss')-to_timestamp(a.call_start_time,'yyyy-mm-dd hh:mi:ss')) second  ''' % vars())

    verticasql.append(''' count(distinct decode(agent_get_num,1,prov_code||call_id,null)),--人工服务电话量 ''' % vars())

    verticasql.append(''' count(distinct number(agent_get_num,1,prov_code||call_id,null)),--人工服务电话量 ''' % vars())

    verticasql.append(''' ,trunc(timestampdiff(MINUTE,to_timestamp('%(ARG_OPTIME_ISO)s'||' 00:00:00','yyyy-mm-dd hh24:mi:ss'), ''' % vars())

    verticasql.append(''' ,trunc(timestampdiff(s,to_timestamp('%(ARG_OPTIME_ISO)s'||' 00:00:00','yyyy-mm-dd hh24:mi:ss'), ''' % vars())

    verticasql.append(''' ,trunc(timestampdiff(second,to_timestamp('%(ARG_OPTIME_ISO)s'||' 00:00:00','yyyy-mm-dd hh24:mi:ss'), ''' % vars())

    verticasql.append(''' ,trunc(timestampdiff(hour,to_timestamp('%(ARG_OPTIME_ISO)s'||' 00:00:00','yyyy-mm-dd hh24:mi:ss'), ''' % vars())

    verticasql.append(''' strcat(a.is_send) over(partition by a.prov_code,a.wrkfm_id) as is_online_deal ''' % vars())

    # yike

    verticasql.append(''' strcat(to_char(nvl(staff_name234, ab.c))) over(partition by a.wrkfm_id) as staff_name ''' % vars())

    verticasql.append(''' regexp_like(xxx,yyy) = 0  ''' % vars())
    verticasql.append(''' regexp_like (statis_time,'(19[0-9]{2})[2-4]{1})') = 0  ''' % vars())
    verticasql.append(''' regexp_like (statis_time,'(19[0-9]{2})[2-4]{1})')=0  ''' % vars())

    verticasql.append(''' (to_timestamp(a.call_end_time,'yyyy-mm-dd hh24:mi:ss')-to_timestamp(a.call_start_time,'yyyy-mm-dd hh24:mi:ss')) second  ''' % vars())



    vPama(dicts,dates)

    vEnd(name,dates)

    # table name


    verticasql.append('''select talk_duration/1000 from tb_rp_ct_86hl_10086_skill_monitor_day_2 ''' % vars())

    verticasql.append('''select talk_duration/1000.6 from tb_rp_ct_86hl_10086_skill_monitor_day_2 ''' % vars())

    verticasql.append('''select talk_duration/1000.0 from tb_rp_ct_86hl_10086_skill_monitor_day_2 ''' % vars())

    verticasql.append('''select talk_duration/1000 from tb_rp_ct_86hl_10086_skill_monitor_day_3 ''' % vars())

    verticasql.append('''select talk_duration/1000 from tb_rp_ct_86hl_10086_skill_monitor_day_1_tmp ''' % vars())

    verticasql.append('''select talk_duration/1000 from dual ''' % vars())

    verticasql.append(''' insert /*+ direct */ into csapsi.tb_si_ct_qymn_notsatisfy_rate_mon1 ''' % vars())

    verticasql.append(''' insert /*+ direct */into csapsi.tb_si_ct_qymn_notsatisfy_rate_mon2 ''' % vars())

    verticasql.append(''' select /*+ direct */ from csapsi.tb_si_ct_qymn_notsatisfy_rate_mon3 ''' % vars())

    verticasql.append(''' select /*+ direct */from csapsi.tb_si_ct_qymn_notsatisfy_rate_mon4 ''' % vars())

    verticasql.append(''' select /*+ direct */from (select xxx from csapsi.tb_si_ct_qymn_notsatisfy_rate_mon5) ''' % vars())

    verticasql.append(''' create table csapsi.tb_si_ct_qymn_notsatisfy_rate_mon6 ''' % vars())
    verticasql.append(''' insert into csapsi.tb_si_ct_qymn_notsatisfy_rate_mon6 ''' % vars())

    verticasql.append(''' create table xx1.tb_si_ct_qymn_notsatisfy_rate_mon7 ''' % vars())
    verticasql.append(''' insert into xx1.tb_si_ct_qymn_notsatisfy_rate_mon7 ''' % vars())

    verticasql.append(''' insert into csapsi.tb_si_ct_qymn_notsatisfy_rate_mon ''' % vars())
    verticasql.append(''' insert into csapsi.TB_SI_CT_QYMN_NOTSATISFY_RATE_MON ''' % vars())
    verticasql.append(''' insert into CSAPSI.TB_SI_CT_QYMN_NOTSATISFY_RATE_MON ''' % vars())
    verticasql.append(''' insert into csapsi.TB_SI_CT_QYMN_NOTSATISFY_RATE_MON0 ''' % vars())


    verticasql.append(''' select from ss1 as (select * from xx1.tb_si_ct_qymn_notsatisfy_rate_mon8) ''' % vars())

    verticasql.append(''' select from -- tt1.ss1Not tt1.ss2Not 
        tt1.ss3Show  ''' % vars())

    verticasql.append(''' select from tt1.ss4Show join tt1.ss5Show ''' % vars())

    verticasql.append(''' select from tt1.ss6Show--tt1..ss7NotShow ''' % vars())


    verticasql.append('''
         create    local    temporary    table xxxxx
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
         create    local    temporary    table xxxxx
         (            
              prov_code             varchar(6)       --省份编码
              ,skill_id             varchar(30)      --技能队列id
              ,device_type           int   ,  --技能队列名称     
              is_flow_ivr   varchar(60),
              contact_sort2 int,
                )
         ON COMMIT PRESERVE ROWS
         ORDER BY skill_id,
            id_again
         SEGMENTED BY hash(skill_id) ALL NODES
        '''%vars())

    verticasql =''' select lag(is_staffXXXXXX, 6, 7) from csaprp.tb_rp_ct_86hl_10086_skill_monitor_day
                   lag(is_num,8,0) where statis_date = '%(ARG_OPTIME)s'
                        where a.device_type = 1 and a.device_type=1 then 1 ''' % vars()

    verticasql.append(
        '''
         create    local    temporary    table xxxxx
         (            
              prov_code             varchar(6)       --省份编码
                )
        '''%vars())

    # manual work merge test area

    verticasql.append(''' (to_timestamp(max(t.call_end)over(partition by t.real_call_id,t.prov_code), 'yyyy-MM-dd HH24:mi:ss')-to_timestamp(mi(t.wait_begin)over(partition by t.real_call_id,t.prov_code), 'yyyy-MM-dd HH24:mi:ss'))second  ''' % vars())

    verticasql.append(''' (to_timestamp(a.call_end_time,'yyyy-MM-dd HH24:mi:ss')-to_timestamp(a.call_start_time,'yyyy-MM-dd HH24:mi:ss'))second''' % vars())

    verticasql.append(''' (to_timestamp(a.call_end_time,'yyyy-MM-dd hh:mi:ss')-to_timestamp(a.call_start_time,'yyyy-MM-dd hh:mi:ss'))second''' % vars())

    verticasql.append(''' when to_char(to_timestamp(b.mode_time, 'yyyy-mm-dd hh24:mi:ss')-1, 'yyyymmdd')=substr(b.file_stat,1,8) and to_timestamp(b.mode_time,'yyyy-mm-dd hh24:mi:ss') < to_timestamp(b.file_stat, 'yyyymmdd') + 1.25 then 1 ''' % vars())


    verticasql.append(''' then   decode(substr(callee_no,1,length(callee_no)-4),''' % vars())


    verticasql.append(''' lpad(to_char(randomint(59)),2, '0' || lpad(to_char(randomint(59)), 2, '0') acpt_time ,  ---咨询请求受理时间 ''' % vars())

    # bug found

    verticasql.append(''' (to_timestamp(a.call_end_time,'yyyy-MM-dd hh:mi:ss')-to_timestamp(a.call_start_time,'yyyy-MM-dd hh:mi:ss'))second
        '''%vars())

    verticasql.append(''' (to_timestamp(a.call_end_time,'yyyy-MM-dd hh:mi:ss')-to_timestamp(a.call_start_time,'yyyy-MM-dd hh:mi:ss'))second
    (to_timestamp(a.call_end_time,'yyyy-MM-dd hh:mi:ss')-to_timestamp(a.call_start_time,'yyyy-MM-dd hh:mi:ss'))second
    (to_timestamp(a.call_end_time,'yyyy-MM-dd hh:mi:ss')-to_timestamp(a.call_start_time,'yyyy-MM-dd hh:mi:ss'))second
        '''%vars())

    verticasql.append(''' (to_timestamp(a.call_end_time,'yyyy-MM-dd hh:mi:ss')-to_timestamp(a.call_start_time,'yyyy-MM-dd hh:mi:ss'))second
    (to_timestamp(max(a.call_end)over(partition by t.real_call_id,t.prov_code),'yyyy-MM-dd HH24:mi:ss')-to_timestamp(min(a.wait_begin)over(partition by t.real_call_id,t.prov_code),'yyyy-MM-dd HH24:mi:ss'))second
    (to_timestamp(a.call_end_time,'yyyy-MM-dd hh:mi:ss')-to_timestamp(a.call_start_time,'yyyy-MM-dd hh:mi:ss'))second
        '''%vars())

except Exception,e:
    vExcept(name,dates,taskPosition,e) 
finally:
    #关闭会话，释放连接
    if hasattr(conn, "close") and callable(conn.close):
        conn.close()
        print("the connection is closed successfully!")

