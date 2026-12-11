CREATE TABLE csaprp.tb_rp_ct_vona_busi_hand_succ_day3
(
    statis_month varchar(8) NOT NULL,
    distinct_id varchar(100),
    call_id varchar(40),
    begin_play varchar(20),
    business_name varchar(150),
    par_busi_name varchar(240)
)
PARTITION BY (tb_rp_ct_vona_busi_hand_succ_day3.statis_month);



SELECT MARK_DESIGN_KSAFE(0);

