create schema if not exists csapdws;

drop TABLE if exists csapdws.tb_dws_ct_vona_commu_day;

CREATE TABLE csapdws.tb_dws_ct_vona_commu_day
(
    statis_date varchar(8) NOT NULL,
    belong_prov_code varchar(10),
    belong_area_code varchar(10),
    level_id varchar(60),
    brand_id varchar(50),
    phone_num varchar(19),
    hour_id varchar(2),
    prov_code varchar(10),
    area_code varchar(10),
    intr_id varchar(10),
    ext_id varchar(10),
    ext_type varchar(100),
    ext_name varchar(300),
    call_id varchar(100),
    call_dst_id varchar(50),
    call_dur_seconds int,
    call_start_time varchar(25),
    call_end_time varchar(25),
    panoramic_wav varchar(200),
    ab_plan varchar(150),
    ab_version varchar(60),
    ab_test varchar(20),
    if_sj int,
    inter_idx varchar(30),
    if_voice int,
    if_timeout int,
    if_nomatch int,
    if_busi int,
    if_yz int,
    flow_result varchar(300),
    par_busi_id varchar(10),
    par_busi_name varchar(300),
    busi_cengji_id varchar(8),
    busi_id varchar(10),
    busi_name varchar(300),
    busi_jk_type varchar(11),
    if_busi_success int,
    interface_cnt int,
    interface_success_cnt int,
    if_satisfy_sms_send int,
    if_vaild_satisfy_reply int,
    if_vaild_reply int,
    if_my int,
    if_bmy int,
    reply_content varchar(2),
    if_unsatisfy_sms_send int,
    if_vaild_unsatisfy_reply int,
    unsatisfy_reason varchar(2),
    if_busi_result_send int,
    if_handle_busi_succes int,
    inter_no varchar(50),
    rec_text varchar(6000),
    if_busi_arrv int,
    if_first_trans int,
    if_handle_busi int,
    c1 varchar(80),
    c2 varchar(80),
    c3 varchar(80)
)
PARTITION BY (tb_dws_ct_vona_commu_day.statis_date);

COMMENT ON TABLE csapdws.tb_dws_ct_vona_commu_day IS '语音导航交互明细模型';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.statis_date IS '日期';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.belong_prov_code IS '用户归属地省份编码';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.belong_area_code IS '用户归属地地市编码';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.level_id IS '星级ID';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.brand_id IS '品牌ID';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.phone_num IS '用户号码(主叫号码)';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.hour_id IS '小时';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.prov_code IS '呼叫地省份编码';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.area_code IS '呼叫地地市编码';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.intr_id IS '入口ID';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.ext_id IS '出口ID';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.ext_type IS '出口类型';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.ext_name IS '出口名称';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.call_id IS '通话ID';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.call_dst_id IS '被叫号码';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.call_dur_seconds IS '通话时长(秒)';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.call_start_time IS '通话开始时间';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.call_end_time IS '通话结束时间';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.panoramic_wav IS '全景音频文件名';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.ab_plan IS 'AB方案名称';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.ab_version IS 'AB方案版本';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.ab_test IS 'AB测试，某个版本或为空';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_sj IS '首解标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.inter_idx IS '交互序号';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_voice IS '有声交互标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_timeout IS '超时交互标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_nomatch IS '拒识交互标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_busi IS '业务标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_yz IS '(业务)叶子节点标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.flow_result IS '识别结果';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.par_busi_id IS '业务大类ID';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.par_busi_name IS '业务大类名称';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.busi_cengji_id IS '业务层级';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.busi_id IS '业务ID';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.busi_name IS '业务名称';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.busi_jk_type IS '接口类型(jk_type)';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_busi_success IS '业务成功标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.interface_cnt IS '接口调用量';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.interface_success_cnt IS '接口调用成功量';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_satisfy_sms_send IS '挂机满意度短信下发标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_vaild_satisfy_reply IS '挂机满意度短信回复标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_vaild_reply IS '挂机满意度短信有效回复标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_my IS '挂机满意度短信回复满意标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_bmy IS '挂机满意度短信回复不满意标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.reply_content IS '挂机满意度短信有效回复内容';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_unsatisfy_sms_send IS '不满意短信下发标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_vaild_unsatisfy_reply IS '不满意短信有效回复标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.unsatisfy_reason IS '不满意原因项';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_first_trans IS '是否首轮转人工标识';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day.if_handle_busi IS '是否办理业务';


CREATE PROJECTION csapdws.tb_dws_ct_vona_commu_day_super /*+basename(tb_dws_ct_vona_commu_day),createtype(L)*/ 
(
 statis_date,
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
 if_handle_busi,
 c1,
 c2,
 c3
)
AS
 SELECT tb_dws_ct_vona_commu_day.statis_date,
        tb_dws_ct_vona_commu_day.belong_prov_code,
        tb_dws_ct_vona_commu_day.belong_area_code,
        tb_dws_ct_vona_commu_day.level_id,
        tb_dws_ct_vona_commu_day.brand_id,
        tb_dws_ct_vona_commu_day.phone_num,
        tb_dws_ct_vona_commu_day.hour_id,
        tb_dws_ct_vona_commu_day.prov_code,
        tb_dws_ct_vona_commu_day.area_code,
        tb_dws_ct_vona_commu_day.intr_id,
        tb_dws_ct_vona_commu_day.ext_id,
        tb_dws_ct_vona_commu_day.ext_type,
        tb_dws_ct_vona_commu_day.ext_name,
        tb_dws_ct_vona_commu_day.call_id,
        tb_dws_ct_vona_commu_day.call_dst_id,
        tb_dws_ct_vona_commu_day.call_dur_seconds,
        tb_dws_ct_vona_commu_day.call_start_time,
        tb_dws_ct_vona_commu_day.call_end_time,
        tb_dws_ct_vona_commu_day.panoramic_wav,
        tb_dws_ct_vona_commu_day.ab_plan,
        tb_dws_ct_vona_commu_day.ab_version,
        tb_dws_ct_vona_commu_day.ab_test,
        tb_dws_ct_vona_commu_day.if_sj,
        tb_dws_ct_vona_commu_day.inter_idx,
        tb_dws_ct_vona_commu_day.if_voice,
        tb_dws_ct_vona_commu_day.if_timeout,
        tb_dws_ct_vona_commu_day.if_nomatch,
        tb_dws_ct_vona_commu_day.if_busi,
        tb_dws_ct_vona_commu_day.if_yz,
        tb_dws_ct_vona_commu_day.flow_result,
        tb_dws_ct_vona_commu_day.par_busi_id,
        tb_dws_ct_vona_commu_day.par_busi_name,
        tb_dws_ct_vona_commu_day.busi_cengji_id,
        tb_dws_ct_vona_commu_day.busi_id,
        tb_dws_ct_vona_commu_day.busi_name,
        tb_dws_ct_vona_commu_day.busi_jk_type,
        tb_dws_ct_vona_commu_day.if_busi_success,
        tb_dws_ct_vona_commu_day.interface_cnt,
        tb_dws_ct_vona_commu_day.interface_success_cnt,
        tb_dws_ct_vona_commu_day.if_satisfy_sms_send,
        tb_dws_ct_vona_commu_day.if_vaild_satisfy_reply,
        tb_dws_ct_vona_commu_day.if_vaild_reply,
        tb_dws_ct_vona_commu_day.if_my,
        tb_dws_ct_vona_commu_day.if_bmy,
        tb_dws_ct_vona_commu_day.reply_content,
        tb_dws_ct_vona_commu_day.if_unsatisfy_sms_send,
        tb_dws_ct_vona_commu_day.if_vaild_unsatisfy_reply,
        tb_dws_ct_vona_commu_day.unsatisfy_reason,
        tb_dws_ct_vona_commu_day.if_busi_result_send,
        tb_dws_ct_vona_commu_day.if_handle_busi_succes,
        tb_dws_ct_vona_commu_day.inter_no,
        tb_dws_ct_vona_commu_day.rec_text,
        tb_dws_ct_vona_commu_day.if_busi_arrv,
        tb_dws_ct_vona_commu_day.if_first_trans,
        tb_dws_ct_vona_commu_day.if_handle_busi,
        tb_dws_ct_vona_commu_day.c1,
        tb_dws_ct_vona_commu_day.c2,
        tb_dws_ct_vona_commu_day.c3
 FROM csapdws.tb_dws_ct_vona_commu_day
 ORDER BY tb_dws_ct_vona_commu_day.statis_date,
          tb_dws_ct_vona_commu_day.belong_prov_code,
          tb_dws_ct_vona_commu_day.belong_area_code,
          tb_dws_ct_vona_commu_day.level_id,
          tb_dws_ct_vona_commu_day.brand_id,
          tb_dws_ct_vona_commu_day.phone_num,
          tb_dws_ct_vona_commu_day.hour_id,
          tb_dws_ct_vona_commu_day.prov_code
SEGMENTED BY hash(tb_dws_ct_vona_commu_day.statis_date, tb_dws_ct_vona_commu_day.hour_id, tb_dws_ct_vona_commu_day.call_dur_seconds, tb_dws_ct_vona_commu_day.if_sj, tb_dws_ct_vona_commu_day.if_voice, tb_dws_ct_vona_commu_day.if_timeout, tb_dws_ct_vona_commu_day.if_nomatch, tb_dws_ct_vona_commu_day.if_busi) ALL NODES OFFSET 0;


SELECT MARK_DESIGN_KSAFE(0);


create schema if not exists xx1;

drop TABLE if exists xx1.tb_dws_ct_vona_commu_day;

CREATE TABLE xx1.tb_dws_ct_vona_commu_day
(
    statis_date varchar(8) NOT NULL,
    belong_prov_code varchar(10),
    belong_area_code varchar(10),
    level_id varchar(60),
    brand_id varchar(50),
    phone_num varchar(19),
    hour_id varchar(2),
    prov_code varchar(10),
    area_code varchar(10),
    intr_id varchar(10),
    ext_id varchar(10),
    ext_type varchar(100),
    ext_name varchar(300),
    call_id varchar(100),
    call_dst_id varchar(50),
    call_dur_seconds int,
    call_start_time varchar(25),
    call_end_time varchar(25),
    panoramic_wav varchar(200),
    ab_plan varchar(150),
    ab_version varchar(60),
    ab_test varchar(20),
    if_sj int,
    inter_idx varchar(30),
    if_voice int,
    if_timeout int,
    if_nomatch int,
    if_busi int,
    if_yz int,
    flow_result varchar(300),
    par_busi_id varchar(10),
    par_busi_name varchar(300),
    busi_cengji_id varchar(8),
    busi_id varchar(10),
    busi_name varchar(300),
    busi_jk_type varchar(11),
    if_busi_success int,
    interface_cnt int,
    interface_success_cnt int,
    if_satisfy_sms_send int,
    if_vaild_satisfy_reply int,
    if_vaild_reply int,
    if_my int,
    if_bmy int,
    reply_content varchar(2),
    if_unsatisfy_sms_send int,
    if_vaild_unsatisfy_reply int,
    unsatisfy_reason varchar(2),
    if_busi_result_send int,
    if_handle_busi_succes int,
    inter_no varchar(50),
    rec_text varchar(6000),
    if_busi_arrv int,
    if_first_trans int,
    if_handle_busi int,
    c1 varchar(80),
    c2 varchar(80),
    c3 varchar(80)
)
PARTITION BY (tb_dws_ct_vona_commu_day.statis_date);

COMMENT ON TABLE xx1.tb_dws_ct_vona_commu_day IS '语音导航交互明细模型';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.statis_date IS '日期';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.belong_prov_code IS '用户归属地省份编码';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.belong_area_code IS '用户归属地地市编码';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.level_id IS '星级ID';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.brand_id IS '品牌ID';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.phone_num IS '用户号码(主叫号码)';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.hour_id IS '小时';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.prov_code IS '呼叫地省份编码';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.area_code IS '呼叫地地市编码';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.intr_id IS '入口ID';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.ext_id IS '出口ID';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.ext_type IS '出口类型';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.ext_name IS '出口名称';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.call_id IS '通话ID';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.call_dst_id IS '被叫号码';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.call_dur_seconds IS '通话时长(秒)';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.call_start_time IS '通话开始时间';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.call_end_time IS '通话结束时间';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.panoramic_wav IS '全景音频文件名';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.ab_plan IS 'AB方案名称';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.ab_version IS 'AB方案版本';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.ab_test IS 'AB测试，某个版本或为空';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_sj IS '首解标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.inter_idx IS '交互序号';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_voice IS '有声交互标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_timeout IS '超时交互标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_nomatch IS '拒识交互标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_busi IS '业务标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_yz IS '(业务)叶子节点标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.flow_result IS '识别结果';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.par_busi_id IS '业务大类ID';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.par_busi_name IS '业务大类名称';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.busi_cengji_id IS '业务层级';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.busi_id IS '业务ID';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.busi_name IS '业务名称';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.busi_jk_type IS '接口类型(jk_type)';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_busi_success IS '业务成功标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.interface_cnt IS '接口调用量';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.interface_success_cnt IS '接口调用成功量';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_satisfy_sms_send IS '挂机满意度短信下发标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_vaild_satisfy_reply IS '挂机满意度短信回复标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_vaild_reply IS '挂机满意度短信有效回复标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_my IS '挂机满意度短信回复满意标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_bmy IS '挂机满意度短信回复不满意标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.reply_content IS '挂机满意度短信有效回复内容';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_unsatisfy_sms_send IS '不满意短信下发标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_vaild_unsatisfy_reply IS '不满意短信有效回复标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.unsatisfy_reason IS '不满意原因项';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_first_trans IS '是否首轮转人工标识';

COMMENT ON COLUMN xx1.tb_dws_ct_vona_commu_day.if_handle_busi IS '是否办理业务';


CREATE PROJECTION xx1.tb_dws_ct_vona_commu_day_super /*+basename(tb_dws_ct_vona_commu_day),createtype(L)*/
(
 statis_date,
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
 if_handle_busi,
 c1,
 c2,
 c3
)
AS
 SELECT tb_dws_ct_vona_commu_day.statis_date,
        tb_dws_ct_vona_commu_day.belong_prov_code,
        tb_dws_ct_vona_commu_day.belong_area_code,
        tb_dws_ct_vona_commu_day.level_id,
        tb_dws_ct_vona_commu_day.brand_id,
        tb_dws_ct_vona_commu_day.phone_num,
        tb_dws_ct_vona_commu_day.hour_id,
        tb_dws_ct_vona_commu_day.prov_code,
        tb_dws_ct_vona_commu_day.area_code,
        tb_dws_ct_vona_commu_day.intr_id,
        tb_dws_ct_vona_commu_day.ext_id,
        tb_dws_ct_vona_commu_day.ext_type,
        tb_dws_ct_vona_commu_day.ext_name,
        tb_dws_ct_vona_commu_day.call_id,
        tb_dws_ct_vona_commu_day.call_dst_id,
        tb_dws_ct_vona_commu_day.call_dur_seconds,
        tb_dws_ct_vona_commu_day.call_start_time,
        tb_dws_ct_vona_commu_day.call_end_time,
        tb_dws_ct_vona_commu_day.panoramic_wav,
        tb_dws_ct_vona_commu_day.ab_plan,
        tb_dws_ct_vona_commu_day.ab_version,
        tb_dws_ct_vona_commu_day.ab_test,
        tb_dws_ct_vona_commu_day.if_sj,
        tb_dws_ct_vona_commu_day.inter_idx,
        tb_dws_ct_vona_commu_day.if_voice,
        tb_dws_ct_vona_commu_day.if_timeout,
        tb_dws_ct_vona_commu_day.if_nomatch,
        tb_dws_ct_vona_commu_day.if_busi,
        tb_dws_ct_vona_commu_day.if_yz,
        tb_dws_ct_vona_commu_day.flow_result,
        tb_dws_ct_vona_commu_day.par_busi_id,
        tb_dws_ct_vona_commu_day.par_busi_name,
        tb_dws_ct_vona_commu_day.busi_cengji_id,
        tb_dws_ct_vona_commu_day.busi_id,
        tb_dws_ct_vona_commu_day.busi_name,
        tb_dws_ct_vona_commu_day.busi_jk_type,
        tb_dws_ct_vona_commu_day.if_busi_success,
        tb_dws_ct_vona_commu_day.interface_cnt,
        tb_dws_ct_vona_commu_day.interface_success_cnt,
        tb_dws_ct_vona_commu_day.if_satisfy_sms_send,
        tb_dws_ct_vona_commu_day.if_vaild_satisfy_reply,
        tb_dws_ct_vona_commu_day.if_vaild_reply,
        tb_dws_ct_vona_commu_day.if_my,
        tb_dws_ct_vona_commu_day.if_bmy,
        tb_dws_ct_vona_commu_day.reply_content,
        tb_dws_ct_vona_commu_day.if_unsatisfy_sms_send,
        tb_dws_ct_vona_commu_day.if_vaild_unsatisfy_reply,
        tb_dws_ct_vona_commu_day.unsatisfy_reason,
        tb_dws_ct_vona_commu_day.if_busi_result_send,
        tb_dws_ct_vona_commu_day.if_handle_busi_succes,
        tb_dws_ct_vona_commu_day.inter_no,
        tb_dws_ct_vona_commu_day.rec_text,
        tb_dws_ct_vona_commu_day.if_busi_arrv,
        tb_dws_ct_vona_commu_day.if_first_trans,
        tb_dws_ct_vona_commu_day.if_handle_busi,
        tb_dws_ct_vona_commu_day.c1,
        tb_dws_ct_vona_commu_day.c2,
        tb_dws_ct_vona_commu_day.c3
 FROM xx1.tb_dws_ct_vona_commu_day
 ORDER BY tb_dws_ct_vona_commu_day.statis_date,
          tb_dws_ct_vona_commu_day.belong_prov_code,
          tb_dws_ct_vona_commu_day.belong_area_code,
          tb_dws_ct_vona_commu_day.level_id,
          tb_dws_ct_vona_commu_day.brand_id,
          tb_dws_ct_vona_commu_day.phone_num,
          tb_dws_ct_vona_commu_day.hour_id,
          tb_dws_ct_vona_commu_day.prov_code
SEGMENTED BY hash(tb_dws_ct_vona_commu_day.statis_date, tb_dws_ct_vona_commu_day.hour_id, tb_dws_ct_vona_commu_day.call_dur_seconds, tb_dws_ct_vona_commu_day.if_sj, tb_dws_ct_vona_commu_day.if_voice, tb_dws_ct_vona_commu_day.if_timeout, tb_dws_ct_vona_commu_day.if_nomatch, tb_dws_ct_vona_commu_day.if_busi) ALL NODES OFFSET 0;


SELECT MARK_DESIGN_KSAFE(0);


create schema if not exists yy1;

drop TABLE if exists yy1.t12345678901234567890123456789012345678901234567890123456789012;


create table yy1.t12345678901234567890123456789012345678901234567890123456789012
(
    statis_date varchar(8) NOT NULL,
    belong_prov_code varchar(10),
    belong_area_code varchar(10),
    level_id varchar(60),
    brand_id varchar(50),
    phone_num varchar(19),
    hour_id varchar(2),
    prov_code varchar(10),
    area_code varchar(10),
    intr_id varchar(10),
    ext_id varchar(10),
    ext_type varchar(100),
    ext_name varchar(300),
    call_id varchar(100),
    call_dst_id varchar(50),
    call_dur_seconds int,
    call_start_time varchar(25),
    call_end_time varchar(25),
    panoramic_wav varchar(200),
    ab_plan varchar(150),
    ab_version varchar(60),
    ab_test varchar(20),
    if_sj int,
    inter_idx varchar(30),
    if_voice int,
    if_timeout int,
    if_nomatch int,
    if_busi int,
    if_yz int,
    flow_result varchar(300),
    par_busi_id varchar(10),
    par_busi_name varchar(300),
    busi_cengji_id varchar(8),
    busi_id varchar(10),
    busi_name varchar(300),
    busi_jk_type varchar(11),
    if_busi_success int,
    interface_cnt int,
    interface_success_cnt int,
    if_satisfy_sms_send int,
    if_vaild_satisfy_reply int,
    if_vaild_reply int,
    if_my int,
    if_bmy int,
    reply_content varchar(2),
    if_unsatisfy_sms_send int,
    if_vaild_unsatisfy_reply int,
    unsatisfy_reason varchar(2),
    if_busi_result_send int,
    if_handle_busi_succes int,
    inter_no varchar(50),
    rec_text varchar(6000),
    if_busi_arrv int,
    if_first_trans int,
    if_handle_busi int,
    c1 varchar(80),
    c2 varchar(80),
    c3 varchar(80)
)
PARTITION BY (t12345678901234567890123456789012345678901234567890123456789012.statis_date);

drop TABLE if exists csapdws.empty_table;

CREATE TABLE csapdws.empty_table
(
    statis_date varchar(8) NOT NULL,
    belong_prov_code varchar(10),
    belong_area_code varchar(10),
    level_id varchar(60)
)
PARTITION BY (empty_table.statis_date);