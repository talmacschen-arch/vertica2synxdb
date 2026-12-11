CREATE OR REPLACE FUNCTION public.drop_partition( text,  text) RETURNS boolean AS $$
declare
  table_name text;
  partition_column_value text;
  drop_partition_sql text;
  add_partition_sql text;
begin
  table_name=$1;
  partition_column_value=$2;

  drop_partition_sql='alter table ' || table_name || ' drop partition if exists ' || 'p_' || partition_column_value ;

  add_partition_sql='alter table ' || table_name ||  ' add partition '  || 'p_' || partition_column_value || ' values (''' || partition_column_value || ''') ';

  execute drop_partition_sql;

  execute add_partition_sql;

  return true;
exception
  when others then
    raise notice 'FAIL, table [%], partition [%], drop_partition_sql [%], add_partition_sql [%]', table_name, partition_column_value, drop_partition_sql, add_partition_sql;
    return false;
end;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION public.add_partition(tabname text, partname text) RETURNS boolean AS $$
declare
  schema_name text;
  table_name text;
  existing_partition_name text;
  add_partition_sql text;
  check_partition_sql text;
begin
  if tabname ~ '\.' then
    schema_name=split_part(tabname,'.',1);
    table_name=split_part(tabname,'.',2);
  ELSE
    schema_name=current_schema();
    table_name=tabname;
  end if;
  schema_name=lower(schema_name);
  table_name=lower(table_name);
  select partitionname into existing_partition_name from pg_partitions where schemaname=schema_name and tablename = table_name and partitionname= 'p_'||partname;
  IF NOT FOUND THEN
    add_partition_sql='alter table ' || schema_name || '.' || table_name || ' add partition '  || 'p_' || partname || ' values (''' || partname || ''') ' ;
    raise notice '%', add_partition_sql;
    execute add_partition_sql;
    return true;
  ELSE
    raise notice 'EXISTING, table [%], partition [%]', table_name, partname;
    return true;
  END IF;
exception
  when others then
    raise notice 'FAIL, table [%], partition [%]', table_name, partname;
    return false;
end;
$$ LANGUAGE plpgsql;
