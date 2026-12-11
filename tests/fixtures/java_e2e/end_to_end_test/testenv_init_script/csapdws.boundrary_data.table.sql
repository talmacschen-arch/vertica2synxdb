create schema if not exists csapdws;

drop table if exists csapdws.t_boundrary_data;

create table csapdws.t_boundrary_data (c1 varchar, c2 varchar);

insert into csapdws.t_boundrary_data values ('data-normal', 'abc');

insert into csapdws.t_boundrary_data values ('data-null', null);

insert into csapdws.t_boundrary_data values ('data-empty-string', '');

insert into csapdws.t_boundrary_data values ('data-null-symbol', '\N');

insert into csapdws.t_boundrary_data values ('data-copy-end-mark-1', '\.');
insert into csapdws.t_boundrary_data values ('data-copy-end-mark-2', 'xxx\.log');
insert into csapdws.t_boundrary_data values ('\.', '\.');
insert into csapdws.t_boundrary_data values ('xxx\.log', 'xxx\.log');
insert into csapdws.t_boundrary_data values ('.', '.');

insert into csapdws.t_boundrary_data values ('data-ss-1', '~' )  ,('data-ss-2', '!' ) ,('data-ss-3', '@' ) ,('data-ss-4', '#' ) ,('data-ss-5', '$' ) ,('data-ss-6', '%' ) ,('data-ss-7', '^' ) ,('data-ss-8', '&' ) ,('data-ss-9', '*' ) ,('data-ss-10', '(' ) ,('data-ss-11', ')' ) ,('data-ss-12', '-' ) ,('data-ss-13', '_' ) ,('data-ss-14', '=' ) ,('data-ss-15', '+' ) ,('data-ss-16', '[' ) ,('data-ss-17', '{' ) ,('data-ss-18', ']' ) ,('data-ss-19', '}' ) ,('data-ss-20', '\' ) ,('data-ss-21', '|' ) ,('data-ss-22', ';' ) ,('data-ss-23', ':' ) ,('data-ss-24', '''' ) ,('data-ss-25', '"' ) ,('data-ss-26', ',' ) ,('data-ss-27', '<' ) ,('data-ss-28', '.' ) ,('data-ss-29', '>' ) ,('data-ss-30', '/' ) ,('data-ss-31', '?' );

insert into csapdws.t_boundrary_data values ('data-ss-900', 'abcd\efg');

insert into csapdws.t_boundrary_data values ('data-ss-901', 'abcd\\efg');

insert into csapdws.t_boundrary_data values ('data-newline-n-way2', 'line-way2-1
      line-way2-2');

commit;

select *, length(c2) from csapdws.t_boundrary_data order by c1;

-- gpfdist has bug, if local text file has \n , not the new line 0A, but real two character \ n , it's transated by gpfdist or kenel to new line
-- insert into csapdws.t_boundrary_data values ('data-newline-n', 'line-n-1\nline-n-2');
-- insert into csapdws.t_boundrary_data values ('data-newline-rn', 'line-rn-1\r\nline-rn-2');
