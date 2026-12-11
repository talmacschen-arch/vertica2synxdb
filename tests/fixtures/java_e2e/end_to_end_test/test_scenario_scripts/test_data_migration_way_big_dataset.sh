testenv_init_script/test-init-drop-create-db.sh

clean_hdfs_testdata()
{
    echo ""
    echo 'curl -i -X DELETE "http://i-vubvtjyc:50070/webhdfs/v1/tmp/hashdata?op=DELETE&recursive=true&user.name=dbadmin"'
    echo ""
    curl -i -X DELETE "http://i-vubvtjyc:50070/webhdfs/v1/tmp/hashdata?op=DELETE&recursive=true&user.name=dbadmin"
}

clean_hdfs_testdata

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=public.perf_test1

migration_way_select_default=" "

migration_way_select_together=" --data-migration-way select-together "

migration_way_select_fetch=" --data-migration-way select-fetch "

migration_way_hdfs=" --data-migration-way hdfs --hdfs-cluster-name paa_cluster --hdfs-host i-vubvtjyc --hdfs-port 50070 --hdfs-folder-root /tmp/hashdata --hdfs-tabledata-clean-action execute --hdfs-tabledata-clean-user dbadmin "

echo ""
echo "migration way"

run_result_code=0

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, model, result [fail]"
  exit $run_result_code
fi

echo "========= default ========="

${run_script} --config ${config_file} --job-type data ${migration_way_select_default} --include-table ${table_name}   --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, data, default, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name}   --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, data, default, result [fail]"
  exit $run_result_code
fi

echo "========= select-together ========="


${run_script} --config ${config_file} --job-type data ${migration_way_select_together} --include-table ${table_name}   --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, data, select-together, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name}   --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, data, select-together, result [fail]"
  exit $run_result_code
fi

echo "========= select-fetch ========="


${run_script} --config ${config_file} --job-type data ${migration_way_select_fetch} --include-table ${table_name}   --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, data, select-fetech, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name}   --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, select-fetech, result [fail]"
  exit $run_result_code
fi

echo "========= hdfs ========="


${run_script} --config ${config_file} --job-type data ${migration_way_hdfs} --include-table ${table_name}   --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, hdfs, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name}   --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, hdfs, result [fail]"
  exit $run_result_code
fi

echo ""
echo "migration way, result [pass]"

exit 0
