-- ============================================================================
-- M6 fixture: real Vertica 25.3.0-8 EXPORT_OBJECTS output.
--
-- Source: live V25 cluster (10.14.6.202:30358, db vertdb), schema v2s_m6, built
-- by tests/fixtures/vertica_export/build_rep_schema.py and captured verbatim via
--   SELECT EXPORT_OBJECTS('', 'v2s_m6');
-- This is the authoritative input corpus for M6a do_parse/do_native_conversion.
--
-- Deliberately exercises: three-part names (default_namespace.<schema>.<table>),
-- type normalization (int/long varchar/varbinary/timestamptz/interval/uuid/
-- geometry/geography/numeric), NOT NULL + DEFAULT, PARTITION BY (table.col),
-- table+column COMMENTs, inline PRIMARY KEY ... DISABLED, a SEGMENTED super
-- projection (distribution-key source) AND an UNSEGMENTED projection on the same
-- table (multi-projection determinism), the /*+basename(...)*/ hint, and the
-- trailing SELECT MARK_DESIGN_KSAFE(n).
-- DO NOT hand-edit; regenerate with build_rep_schema.py if the schema changes.
-- ============================================================================
CREATE SCHEMA default_namespace.v2s_m6;


CREATE TABLE default_namespace.v2s_m6.rep_sales
(
    id int NOT NULL,
    statis_month varchar(6) NOT NULL,
    amount numeric(18,4),
    qty int DEFAULT 0,
    price float,
    is_active boolean DEFAULT true,
    code char(8),
    descr varchar(200),
    note long varchar(60000),
    payload varbinary(100),
    biz_date date,
    created_ts timestamp,
    created_tstz timestamptz,
    span interval,
    uid uuid
)
PARTITION BY (rep_sales.statis_month);

COMMENT ON TABLE default_namespace.v2s_m6.rep_sales IS '代表表_销售_vt';

COMMENT ON COLUMN default_namespace.v2s_m6.rep_sales.statis_month IS '统计月份';

COMMENT ON COLUMN default_namespace.v2s_m6.rep_sales.amount IS '金额';


CREATE TABLE default_namespace.v2s_m6.rep_geo
(
    id int NOT NULL,
    g geometry(1048576),
    gg geography(1048576)
);


CREATE TABLE default_namespace.v2s_m6.rep_pk
(
    k int NOT NULL,
    v varchar(20),
    CONSTRAINT C_PRIMARY PRIMARY KEY (k) DISABLED
);


CREATE PROJECTION default_namespace.v2s_m6.rep_sales_super /*+basename(rep_sales),createtype(L)*/
(
 id,
 statis_month,
 amount,
 qty,
 price,
 is_active,
 code,
 descr,
 note,
 payload,
 biz_date,
 created_ts,
 created_tstz,
 span,
 uid
)
AS
 SELECT rep_sales.id,
        rep_sales.statis_month,
        rep_sales.amount,
        rep_sales.qty,
        rep_sales.price,
        rep_sales.is_active,
        rep_sales.code,
        rep_sales.descr,
        rep_sales.note,
        rep_sales.payload,
        rep_sales.biz_date,
        rep_sales.created_ts,
        rep_sales.created_tstz,
        rep_sales.span,
        rep_sales.uid
 FROM default_namespace.v2s_m6.rep_sales
 ORDER BY rep_sales.id,
          rep_sales.statis_month,
          rep_sales.amount,
          rep_sales.qty,
          rep_sales.price,
          rep_sales.is_active,
          rep_sales.code,
          rep_sales.descr
SEGMENTED BY hash(rep_sales.id, rep_sales.statis_month, rep_sales.amount, rep_sales.qty, rep_sales.price, rep_sales.is_active, rep_sales.code, rep_sales.biz_date) ALL NODES;

CREATE PROJECTION default_namespace.v2s_m6.rep_pk_super /*+basename(rep_pk),createtype(L)*/
(
 k,
 v
)
AS
 SELECT rep_pk.k,
        rep_pk.v
 FROM default_namespace.v2s_m6.rep_pk
 ORDER BY rep_pk.k
SEGMENTED BY hash(rep_pk.k) ALL NODES;

CREATE PROJECTION default_namespace.v2s_m6.rep_sales_unseg
(
 id,
 statis_month,
 amount
)
AS
 SELECT rep_sales.id,
        rep_sales.statis_month,
        rep_sales.amount
 FROM default_namespace.v2s_m6.rep_sales
 ORDER BY rep_sales.id,
          rep_sales.statis_month,
          rep_sales.amount
UNSEGMENTED ALL NODES;


SELECT MARK_DESIGN_KSAFE(1);
