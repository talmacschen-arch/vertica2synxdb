testenv_init_script/test-init-drop-create-db.sh


HDFS_HOST=192.168.192.233
#HDFS_HOST=192.168.179.47
HDFS_HTTP_PORT=50070

clean_hdfs_testdata()
{
    echo ""
    echo "curl -i -X DELETE 'http://${HDFS_HOST}:${HDFS_HTTP_PORT}/webhdfs/v1/tmp/hashdata?op=DELETE&recursive=true&user.name=dbadmin' "
    echo ""
    curl -i -X DELETE "http://${HDFS_HOST}:${HDFS_HTTP_PORT}/webhdfs/v1/tmp/hashdata?op=DELETE&recursive=true&user.name=dbadmin"
}

clean_hdfs_testdata

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csapdws.t_datasplit
target_table_name=csapXXX.t_datasplit

this_script=`basename $0`

HOST=192.168.192.233
PORT=5432
USER=gpadmin
PASSWORD=xxxx
export PGPASSWORD=${PASSWORD}

migrate_data_then_compare()
{
  target_warehosue=$1


  ${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --source-warehouse self_test_source --target-warehouse $target_warehosue

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data migration, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --source-warehouse self_test_source --target-warehouse $target_warehosue

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi
}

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

migrate_data_then_compare self_test_target

echo ""
echo "# alter table add column"
echo ""

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -a -c "alter table ${target_table_name} add column c_xx_1 int, add column c_xx_2 timestamp, add column c_xx_3 varchar"

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -a -c "\d ${target_table_name}" > test_run_result/${this_script}-${table_name}.result

echo ""; echo " diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.result.expect  "; echo "";

diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.result.expect

diff_result_code=$?

if [ $diff_result_code != 0 ];
then
  echo "alter table, result [fail]"
  exit $diff_result_code
fi

# now do data migration and data comparison

migrate_data_then_compare self_test_target

echo "migration， model-data-compare, result [pass]"


echo ""
echo "# one pipeline: model, data, compare. with hdfs way. hd has more columns"
echo ""

hdfs_options=" --data-migration-way hdfs --hdfs-cluster-name paa_cluster --hdfs-host i-vubvtjyc --hdfs-port 50070 --hdfs-folder-root /tmp/hashdata --hdfs-tabledata-clean-action print --hdfs-tabledata-clean-user dbadmin "

hdfs_options_delete=" --data-migration-way hdfs --hdfs-cluster-name paa_cluster --hdfs-host i-vubvtjyc --hdfs-port 50070 --hdfs-folder-root /tmp/hashdata --hdfs-tabledata-clean-action execute --hdfs-tabledata-clean-user dbadmin "

clean_hdfs_testdata

${run_script} --config ${config_file} --job-type data  ${hdfs_options} --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi


echo ""; echo "# ======================== data-compare, hdfs, data split"; echo "";

echo ""; echo "# ======================== data split, command line, one column. "; echo "";

clean_hdfs_testdata

${run_script} --config ${config_file} --job-type data  ${hdfs_options} --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --data-split-column c3 --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi

echo "migration， model-data-compare, hdfs, result [pass]"

echo "all, result [pass]"
