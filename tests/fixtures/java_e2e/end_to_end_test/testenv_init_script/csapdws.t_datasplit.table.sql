create schema if not exists csapdws;

drop table if exists csapdws.t_datasplit;

create table csapdws.t_datasplit (statis_date varchar, c2 varchar, c3 varchar, c4 int) PARTITION BY (t_datasplit.statis_date);;

insert into csapdws.t_datasplit values ('20231122', '20231122 10:10:10', 'abc', 100),('20231122', '20231122 10:10:10', 'abc', 101),('20231122', '20231122 10:10:10', 'abd', 100),('20231122', '20231122 10:11:10', 'abd', 100),('20231122', '20231122 10:11:10', 'abd', null);

insert into csapdws.t_datasplit values ('20231123', '20231123 10:10:10', 'abc', 100),('20231123', '20231123 10:10:10', 'abc', 101),('20231123', '20231123 10:10:10', 'abd', 100),('20231123', '20231123 10:11:10', 'abd', 100),('20231123', '20231123 10:11:10', 'abd', null);

commit;

