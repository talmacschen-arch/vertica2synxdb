create schema if not exists csapdws;

drop table if exists csapdws.t_year_month_day_part_m;

create table csapdws.t_year_month_day_part_m (statis_year varchar, statis_month varchar, statis_date varchar, c2 varchar, c3 int) PARTITION BY (t_year_month_day_part_m.statis_month);

insert into csapdws.t_year_month_day_part_m values ('2023', '202309', '20230922', 'abc', 100),('2023', '202309', '20230923', 'abc', 100),('2023', '202310', '20231022', 'abc', 100),('2024', '202410', '20241022', 'abc', 100);

commit;

create schema if not exists csapdws;

drop table if exists csapdws.t_year_month_day_part_y;

create table csapdws.t_year_month_day_part_y (statis_year varchar, statis_month varchar, statis_date varchar, c2 varchar, c3 int) PARTITION BY (t_year_month_day_part_y.statis_year);

insert into csapdws.t_year_month_day_part_y values ('2023', '202309', '20230922', 'abc', 100),('2023', '202309', '20230923', 'abc', 100),('2023', '202310', '20231022', 'abc', 100),('2024', '202410', '20241022', 'abc', 100);

commit;

create schema if not exists csapdws;

drop table if exists csapdws.t_year_month_day_part_d;

create table csapdws.t_year_month_day_part_d (statis_year varchar, statis_month varchar, statis_date varchar, c2 varchar, c3 int) PARTITION BY (t_year_month_day_part_d.statis_date);

insert into csapdws.t_year_month_day_part_d values ('2023', '202309', '20230922', 'abc', 100),('2023', '202309', '20230923', 'abc', 100),('2023', '202310', '20231022', 'abc', 100),('2024', '202410', '20241022', 'abc', 100);

commit;

create schema if not exists csapdws;

drop table if exists csapdws.t_year_month_day_nopart;

create table csapdws.t_year_month_day_nopart (statis_year varchar, statis_month varchar, statis_date varchar, c2 varchar, c3 int);

insert into csapdws.t_year_month_day_nopart values ('2023', '202309', '20230922', 'abc', 100),('2023', '202309', '20230923', 'abc', 100),('2023', '202310', '20231022', 'abc', 100),('2024', '202410', '20241022', 'abc', 100);

commit;

