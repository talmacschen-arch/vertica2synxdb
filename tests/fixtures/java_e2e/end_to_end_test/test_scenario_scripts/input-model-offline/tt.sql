create table t1 (c1 int ,  c2 varchar(8) not null default to_char("sysdate"(), 'yyyymmdd'));

create table t2 (c1 int ,  c2 varchar(8) not null default to_char(sysdate(), 'yyyymmdd'));

create table t3 (c1 int ,  c2 varchar(8) not null default to_char(sysdate, 'yyyymmdd'));


--

-- scenario 1: table XX, projection XX_tt from XX, comment column on XX_tt_zz, ==> change to comment column on XX_tt

CREATE TABLE csaprp.tb_rp_ct_out_monitor_network_day
(
    statis_date varchar(8),
    call_out_num int,
    contact_num int,
    contact_rate numeric(19,2),
    yx_market_num int
);

COMMENT ON TABLE csaprp.tb_rp_ct_out_monitor_network_day IS '外呼监控全网指标表';


CREATE PROJECTION csaprp.tb_rp_ct_out_monitor_network_day_super /*+basename(tb_rp_ct_out_monitor_network_day),createtype(P)*/
(
 statis_date,
 call_out_num,
 contact_num,
 contact_rate,
 yx_market_num,
)
AS
 SELECT tb_rp_ct_out_monitor_network_day.statis_date,
        tb_rp_ct_out_monitor_network_day.call_out_num,
        tb_rp_ct_out_monitor_network_day.contact_num,
        tb_rp_ct_out_monitor_network_day.contact_rate,
        tb_rp_ct_out_monitor_network_day.yx_market_num,
 FROM csaprp.tb_rp_ct_out_monitor_network_day
 ORDER BY tb_rp_ct_out_monitor_network_day.statis_date
UNSEGMENTED ALL NODES;

COMMENT ON COLUMN csaprp.tb_rp_ct_out_monitor_network_day_super_v1."statis_date" IS '日期';

COMMENT ON COLUMN csaprp.tb_rp_ct_out_monitor_network_day_super_v1."call_out_num" IS '总外呼量';

COMMENT ON COLUMN csaprp.tb_rp_ct_out_monitor_network_day_super_v1."contact_num" IS '接通量';

COMMENT ON COLUMN csaprp.tb_rp_ct_out_monitor_network_day_super_v1."contact_rate" IS '接通率';

COMMENT ON COLUMN csaprp.tb_rp_ct_out_monitor_network_day_super_v1."yx_market_num" IS '营销办理量';


SELECT MARK_DESIGN_KSAFE(1);


-- scenario 2: table XX, projection XX from XX, comment column on XX_zz, ==> change to comment column on XX


CREATE TABLE csaprp.tb_rp_ct_86hl_operation_mon
(
    statis_code int,
    statis_name varchar(20),
    statis_month varchar(6) NOT NULL,
    statis_date varchar(8),
    statis_hour varchar(30)

)
PARTITION BY (tb_rp_ct_86hl_operation_mon.statis_month);

COMMENT ON TABLE csaprp.tb_rp_ct_86hl_operation_mon IS '10086热线运营报表';


CREATE PROJECTION csaprp.tb_rp_ct_86hl_operation_mon /*+createtype(P)*/
(
 statis_code,
 statis_name,
 statis_month,
 statis_date,
 statis_hour,

)
AS
 SELECT tb_rp_ct_86hl_operation_mon.statis_code,
        tb_rp_ct_86hl_operation_mon.statis_name,
        tb_rp_ct_86hl_operation_mon.statis_month,
        tb_rp_ct_86hl_operation_mon.statis_date,
        tb_rp_ct_86hl_operation_mon.statis_hour,

 FROM csaprp.tb_rp_ct_86hl_operation_mon
 ORDER BY tb_rp_ct_86hl_operation_mon.prov_code
SEGMENTED BY hash(tb_rp_ct_86hl_operation_mon.cust_star_level_name) ALL NODES KSAFE 1;

COMMENT ON COLUMN csaprp.tb_rp_ct_86hl_operation_mon_b0."statis_code" IS '统计周期编码';

COMMENT ON COLUMN csaprp.tb_rp_ct_86hl_operation_mon_b0."statis_name" IS '统计周期名称';

COMMENT ON COLUMN csaprp.tb_rp_ct_86hl_operation_mon_b0."statis_month" IS '统计月份';

COMMENT ON COLUMN csaprp.tb_rp_ct_86hl_operation_mon_b0."statis_date" IS '统计日期';

COMMENT ON COLUMN csaprp.tb_rp_ct_86hl_operation_mon_b0."statis_hour" IS '时段';


SELECT MARK_DESIGN_KSAFE(1);


-- scenario 3: table XX, projection XX from XX, comment column on XX, ==> no change


CREATE TABLE csapdws.tb_dws_ct_vona_commu_day
(
    statis_date varchar(8) NOT NULL,
    belong_prov_code varchar(10),
    belong_area_code varchar(10)
)
PARTITION BY (tb_dws_ct_vona_commu_day.statis_date);

CREATE PROJECTION csapdws.tb_dws_ct_vona_commu_day /*+basename(tb_dws_ct_vona_commu_day),createtype(L)*/
(
 statis_date,
 belong_prov_code,
 belong_area_code,
)
AS
 SELECT tb_dws_ct_vona_commu_day.statis_date,
        tb_dws_ct_vona_commu_day.belong_prov_code,
        tb_dws_ct_vona_commu_day.belong_area_code,
 FROM csapdws.tb_dws_ct_vona_commu_day
 ORDER BY tb_dws_ct_vona_commu_day.statis_date,
          tb_dws_ct_vona_commu_day.belong_prov_code,
          tb_dws_ct_vona_commu_day.belong_area_code,
SEGMENTED BY hash(tb_dws_ct_vona_commu_day.statis_date, tb_dws_ct_vona_commu_day.hour_id, tb_dws_ct_vona_commu_day.call_dur_seconds, tb_dws_ct_vona_commu_day.if_sj, tb_dws_ct_vona_commu_day.if_voice, tb_dws_ct_vona_commu_day.if_timeout, tb_dws_ct_vona_commu_day.if_nomatch, tb_dws_ct_vona_commu_day.if_busi) ALL NODES OFFSET 0;


COMMENT ON TABLE csapdws.tb_dws_ct_vona_commu_day IS '语音导航交互明细模型';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.statis_date IS '日期';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.belong_prov_code IS '用户归属地省份编码';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.belong_area_code IS '用户归属地地市编码';



SELECT MARK_DESIGN_KSAFE(0);


 create local temporary table tb_rp_ct_86hl_10086_skill_monitor_day_1_tmp
 (
      prov_code     varchar(6)       --省份编码
      ,skill_id     varchar(30)      --技能队列id
      ,skill_name   varchar(255)     --技能队列名称
      ,skill_type   varchar(1)       --技能队列类型(0 普通队列,1 专席)
      ,cc_id        varchar(50)      --通信云租户编码
      ,vdn_id       int      --VDN编号
      ,special_agent_type   varchar(40)      --专席队列类型
      ,special_agent_name   varchar(300)     --专席队列类型名称
      ,commun_type  varchar (60)     --通信类型
      ,channel_type varchar(60)      --通道类型
      ,cms_skill_type       varchar(60)      --技能类型
      ,is_staff     varchar(60)      --技能类型
      ,is_num       int
)
ON COMMIT PRESERVE ROWS
ORDER BY skill_id
SEGMENTED BY hash(skill_id) ALL NODES
;

CREATE TABLE ngmoc.t1
(
    partition_code char(8) not null default to_char(("sysdate"() - 1), 'yyyymmdd'),
    statis_code int,
    statis_name varchar(20),
    statis_month varchar(6) NOT NULL,
    statis_date varchar(8),
    statis_hour varchar(30)

)
;


CREATE TABLE ngmoc.emp_work_result_log_cur
(
    statis_date varchar(20),
    partition_code varchar(8),
    recommend_no varchar(100),
    statis_month varchar(6),
    serial_num varchar(64) default emp_work_result_log_cur.recommend_no,
    serial_num2 varchar(64) DEFAULT emp_work_result_log_cur.recommend_no,
    statis_hour varchar(30)

)
;


CREATE TABLE ngmoc.t3
(
    partition_code char(8),
    sel_date timestamp not null,
    statis_code int,
    statis_name varchar(20),
    statis_month varchar(6) NOT NULL,
    statis_date varchar(8),
    statis_hour varchar(30)
)
partition by (trunc(t3.sel_date, 'DD'))
;

