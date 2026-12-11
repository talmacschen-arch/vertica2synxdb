create schema if not exists csapdws;

drop TABLE if exists csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col;

CREATE TABLE csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col
(
    statis_date varchar(8) NOT NULL,
    belong_prov_code varchar(10),
    belong_area_code varchar(10),
    level_id varchar(60),
    brand_id varchar(50),
    phone_num varchar(19),
    hour_id varchar(2),
    prov_code varchar(10),
    area_code varchar(10)

)
PARTITION BY (tb_dws_ct_vona_commu_day2_dup_dist_col.statis_date);

COMMENT ON TABLE csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col IS '语音导航交互明细模型';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col.statis_date IS '日期';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col.belong_prov_code IS '用户归属地省份编码';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col.belong_area_code IS '用户归属地地市编码';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col.level_id IS '星级ID';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col.brand_id IS '品牌ID';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col.phone_num IS '用户号码(主叫号码)';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col.hour_id IS '小时';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col.prov_code IS '呼叫地省份编码';

COMMENT ON COLUMN csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col.area_code IS '呼叫地地市编码';

CREATE PROJECTION csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col_super /*+basename(tb_dws_ct_vona_commu_day),createtype(L)*/ 
(
 statis_date,
 belong_prov_code,
 belong_area_code,
 level_id,
 brand_id,
 phone_num,
 hour_id,
 prov_code,
 area_code
)
AS
 SELECT tb_dws_ct_vona_commu_day2_dup_dist_col.statis_date,
        tb_dws_ct_vona_commu_day2_dup_dist_col.belong_prov_code,
        tb_dws_ct_vona_commu_day2_dup_dist_col.belong_area_code,
        tb_dws_ct_vona_commu_day2_dup_dist_col.level_id,
        tb_dws_ct_vona_commu_day2_dup_dist_col.brand_id,
        tb_dws_ct_vona_commu_day2_dup_dist_col.phone_num,
        tb_dws_ct_vona_commu_day2_dup_dist_col.hour_id,
        tb_dws_ct_vona_commu_day2_dup_dist_col.prov_code,
        tb_dws_ct_vona_commu_day2_dup_dist_col.area_code
 FROM csapdws.tb_dws_ct_vona_commu_day2_dup_dist_col
 ORDER BY tb_dws_ct_vona_commu_day2_dup_dist_col.statis_date,
          tb_dws_ct_vona_commu_day2_dup_dist_col.belong_prov_code,
          tb_dws_ct_vona_commu_day2_dup_dist_col.belong_area_code,
          tb_dws_ct_vona_commu_day2_dup_dist_col.level_id,
          tb_dws_ct_vona_commu_day2_dup_dist_col.brand_id,
          tb_dws_ct_vona_commu_day2_dup_dist_col.phone_num,
          tb_dws_ct_vona_commu_day2_dup_dist_col.hour_id,
          tb_dws_ct_vona_commu_day2_dup_dist_col.prov_code
SEGMENTED BY hash(tb_dws_ct_vona_commu_day2_dup_dist_col.statis_date, tb_dws_ct_vona_commu_day2_dup_dist_col.hour_id, tb_dws_ct_vona_commu_day2_dup_dist_col.prov_code, tb_dws_ct_vona_commu_day2_dup_dist_col.area_code, tb_dws_ct_vona_commu_day2_dup_dist_col.hour_id, tb_dws_ct_vona_commu_day2_dup_dist_col.prov_code) ALL NODES OFFSET 0;


SELECT MARK_DESIGN_KSAFE(0);
