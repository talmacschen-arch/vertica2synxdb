testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

HOST=192.168.192.233
PORT=5432
USER=gpadmin
PASSWORD=xxxx
export PGPASSWORD=${PASSWORD}

table_name=csapdws.pk

for table_name in csapdws.t_pk  csapdws.t_uk;
do

  echo ""
  echo "--- table: $table_name ---"
  echo ""

  echo ""
  echo "# one pipeline: model, data, compare. "
  echo ""

  ${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "model migration, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data migration, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

done

#
# extra test here, to test options --try-get-data-anyway
# it also has tested when input column is not a partition column.
#

table_name="csapdws.t_pk"
target_table_name="csapXXX.t_pk"

# should return zero row

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "delete from ${target_table_name}"

${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --stat-column c1 --stat-column-value 100

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

# check, should be ZERO rows

this_script=`basename $0`

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "select count(*) from ${target_table_name}" > test_run_result/${this_script}-${table_name}.result

echo ""; echo " diff -b test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-data-online/${this_script}-${table_name}.result.0row.expect  "; echo "";
diff -b test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-data-online/${this_script}-${table_name}.result.0row.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi


# should return all row (9 row)

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "delete from ${target_table_name}"

${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --stat-column c1 --stat-column-value 100 --try-get-data-anyway true

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

# check, should be 9 rows

this_script=`basename $0`

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "select count(*) from ${target_table_name}" > test_run_result/${this_script}-${table_name}.result

echo ""; echo " diff -b test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-data-online/${this_script}-${table_name}.result.9row.expect  "; echo "";
diff -b test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-data-online/${this_script}-${table_name}.result.9row.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

echo "migration， model-data-compare, result [pass]"

<< COMMENT

todo: fail if drop partition failed, check column is partition column or not, if not, don't call drop partition..
current behavior: when table does not have partition, but input a column as where condition, drop partition would fail, and data migration continue,

db1test_hashdata=# select drop_partition('csapXXX.t_pk', '2');
NOTICE:  partition "p_2" of relation "t_pk" does not exist, skipping
CONTEXT:  SQL statement "alter table csapXXX.t_pk drop partition if exists p_2"
PL/pgSQL function drop_partition(text,text) line 15 at EXECUTE statement
NOTICE:  FAIL, table [csapXXX.t_pk], partition [2], drop_partition_sql [alter table csapXXX.t_pk drop partition if exists p_2], add_partition_sql [alter table csapXXX.t_pk add partition p_2 values ('2') ]
 drop_partition
----------------
 f
(1 row)

db1test_hashdata=# alter table csapXXX.t_pk drop partition if exists p_2 ;
NOTICE:  partition "p_2" of relation "t_pk" does not exist, skipping
ALTER TABLE
db1test_hashdata=# alter table csapXXX.t_pk add partition p_2 values ('2') ;
ERROR:  relation "t_pk" is not partitioned
db1test_hashdata=#

COMMENT
