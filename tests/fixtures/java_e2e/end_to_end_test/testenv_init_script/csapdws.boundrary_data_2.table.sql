create schema if not exists csapdws;

drop table if exists csapdws.t_boundrary_data_2;

create table csapdws.t_boundrary_data_2 (statis_date varchar, cc int, c1 varchar, c2 varchar);

insert into csapdws.t_boundrary_data_2 values ('20240201', round(random() * 1000), 'data-normal', 'abc');

insert into csapdws.t_boundrary_data_2 values ('20240201', round(random() * 1000), 'data-null', null);

insert into csapdws.t_boundrary_data_2 values ('20240201', round(random() * 1000), 'data-empty-string', '');

insert into csapdws.t_boundrary_data_2 values ('20240201', round(random() * 1000), 'data-null-symbol', '\N');

insert into csapdws.t_boundrary_data_2 values ('20240201', round(random() * 1000), 'data-copy-end-mark-1', '\.');
insert into csapdws.t_boundrary_data_2 values ('20240201', round(random() * 1000), 'data-copy-end-mark-2', 'xxx\.log');
insert into csapdws.t_boundrary_data_2 values ('20240201', round(random() * 1000), '\.', '\.');
insert into csapdws.t_boundrary_data_2 values ('20240201', round(random() * 1000), 'xxx\.log', 'xxx\.log');
insert into csapdws.t_boundrary_data_2 values ('20240201', round(random() * 1000), '.', '.');

insert into csapdws.t_boundrary_data_2 values ('20240202', round(random() * 1000), 'data-ss-1', '~' )  ,('20240202', round(random() * 1000), 'data-ss-2', '!' ) ,('20240201', round(random() * 1000), 'data-ss-3', '@' ) ,('20240201', round(random() * 1000), 'data-ss-4', '#' ) ,('20240201', round(random() * 1000), 'data-ss-5', '$' ) ,('20240201', round(random() * 1000), 'data-ss-6', '%' ) ,('20240201', round(random() * 1000), 'data-ss-7', '^' ) ,('20240201', round(random() * 1000), 'data-ss-8', '&' ) ,('20240201', round(random() * 1000), 'data-ss-9', '*' ) ,('20240201', round(random() * 1000), 'data-ss-10', '('  ) ,('20240201', round(random() * 1000), 'data-ss-11', ')' ) ,('20240201', round(random() * 1000), 'data-ss-12', '-' ) ,('20240201', round(random() * 1000), 'data-ss-13', '_' ) ,('20240201', round(random() * 1000), 'data-ss-14', '=' ) ,('20240201', round(random() * 1000), 'data-ss-15', '+' ) ,('20240201', round(random() * 1000), 'data-ss-16', '[' ) ,('20240201', round(random() * 1000), 'data-ss-17', '{' ) ,('20240201', round(random() * 1000), 'data-ss-18', ']' ) ,('20240201', round(random() * 1000), 'data-ss-19', '}' ) ,('20240201', round(random() * 1000), 'data-ss-20', '\' ) ,('20240201', round(random() * 1000), 'data-ss-21', '|' ) ,('20240201', round(random() * 1000), 'data-ss-22', ';' ) ,('20240201', round(random() * 1000), 'data-ss-23', ':' ) ,('20240201', round(random() * 1000), 'data-ss-24', '''' ) ,('20240201', round(random() * 1000), 'data-ss-25', '"' ) ,('20240201', round(random() * 1000), 'data-ss-26', ',' ) ,('20240201', round(random() * 1000), 'data-ss-27', '<' ) ,('20240201', round(random() * 1000), 'data-ss-28', '.' ) ,('20240201', round(random() * 1000), 'data-ss-29', '>' ) ,('20240201', round(random() * 1000), 'data-ss-30', '/' ) ,('20240203', round(random() * 1000), 'data-ss-31', '?' );


insert into csapdws.t_boundrary_data_2 values ('20240203', round(random() * 1000), 'data-newline-n-way2', 'line-way2-1
      line-way2-2');

commit;

select *, length(c2) from csapdws.t_boundrary_data_2 order by c1;

-- gpfdist has bug, if local text file has \n , not the new line 0A, but real two character \ n , it's transated by gpfdist or kenel to new line
-- insert into csapdws.t_boundrary_data_2 values ('data-newline-n', 'line-n-1\nline-n-2');
-- insert into csapdws.t_boundrary_data_2 values ('data-newline-rn', 'line-rn-1\r\nline-rn-2');
