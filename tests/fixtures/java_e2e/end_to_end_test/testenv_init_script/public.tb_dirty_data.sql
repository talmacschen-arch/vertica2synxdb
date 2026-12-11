drop table if exists tb_dirty_data;
create table tb_dirty_data (c1 int, c2 varchar);
insert into tb_dirty_data values (1, 'abc');
insert into tb_dirty_data values (2, 'ABCDDD');
insert into tb_dirty_data values (3, 'abc');
insert into tb_dirty_data values (4, 'a"bc');
insert into tb_dirty_data values (5, 'a"kkk"bc');
insert into tb_dirty_data values (6, 'abc');
commit;
