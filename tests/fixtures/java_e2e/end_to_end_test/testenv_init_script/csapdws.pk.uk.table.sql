create schema if not exists csapdws;

drop table if exists csapdws.t_pk;

create table csapdws.t_pk (c1 int, c2 varchar, primary key (c1));

insert into csapdws.t_pk values (1, 'abc'),(2, 'abc'),(3,'abc'),(4, 'ab"c'),(5,'ab""c'),(6,'a"b"c'),(7, null),(8, null),(9, null);

drop table if exists csapdws.t_uk;

create table csapdws.t_uk (c1 int unique, c2 varchar);

insert into csapdws.t_uk values (1, 'abc'),(2, 'abc'),(3,'abc'),(4, 'ab"c'),(5,'ab""c'),(6,'a"b"c'),(7, null),(8, null),(9, null);

commit;


