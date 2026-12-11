<< COMMENT_END

if using vertica docker, it need to access hdfs machine which might use hostname, need to have dsn to solve it or config it in /etc/hosts, otherwise it might fail like

|| start, execute sql [EXPORT TO PARQUET(directory='hdfs:///tmp/hashdata/csapXXX/place1/input-data/csapdws.t_datasplit/statis_date-20231122/split-0') AS select * from csapdws.t_datasplit  where ( statis_date = '20231122' ) ]

|| [Vertica][VJDBC](5861) ERROR: Error calling processPartition() in User Function ParquetExport at [/data/jenkins/workspace/RE-ReleaseBuilds/RE-Laserbeam_2/server/udx/supported/ParquetExport/ParquetExport.cpp:1596], error code: 0, message: <ParquetExport> ERROR: Error opening file [hdfs:///tmp/hashdata/csapXXX/place1/input-data/csapdws.t_datasplit/statis_date-20231122/split-03YCPXqr1/6159b4de-v_vmart_node0001-140591023240960-0.parquet] for write: Curl Error: Couldn't resolve host name
OS Error: Success
Error Details: Could not resolve host: i-vubvtjyc

COMMENT_END

testenv_init_script/test-init-drop-create-db.sh

HDFS_HOST=192.168.192.233
HDFS_HTTP_PORT=50070


clean_hdfs_testdata()
{
    echo ""
    echo "curl -i -X DELETE 'http://${HDFS_HOST}:${HDFS_HTTP_PORT}/webhdfs/v1/tmp/hashdata?op=DELETE&recursive=true&user.name=dbadmin' "
    echo ""
    curl -i -X DELETE "http://${HDFS_HOST}:${HDFS_HTTP_PORT}/webhdfs/v1/tmp/hashdata?op=DELETE&recursive=true&user.name=dbadmin"
}

clean_hdfs_testdata

script_absolute_path=$(readlink -f $0)
script_absolute_dir=`dirname ${script_absolute_path}`

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csapdws.t_datasplit

hdfs_options=" --data-migration-way hdfs --hdfs-cluster-name paa_cluster --hdfs-host ${HDFS_HOST} --hdfs-port ${HDFS_HTTP_PORT} --hdfs-folder-root /tmp/hashdata --hdfs-tabledata-clean-action print --hdfs-tabledata-clean-user dbadmin "

hdfs_options_delete=" --data-migration-way hdfs --hdfs-cluster-name paa_cluster --hdfs-host ${HDFS_HOST} --hdfs-port ${HDFS_HTTP_PORT} --hdfs-folder-root /tmp/hashdata --hdfs-tabledata-clean-action execute --hdfs-tabledata-clean-user dbadmin "


run_result_code=0

echo ""; echo "migration， model-data-compare, data-split, csapdws.t_datasplit --> cspXXX.t_datasplit"; echo "";

echo ""; echo "# ======================== init, model-data-compare, basic"; echo "";

clean_hdfs_testdata

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type data  --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --source-warehouse self_test_source --target-warehouse self_test_target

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

echo ""; echo "# ======================== data-compare, hdfs "; echo "";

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

echo ""; echo "# ======================== data split, command line, column expression, in file "; echo "";

clean_hdfs_testdata

${run_script} --config ${config_file} --job-type data  ${hdfs_options} --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --data-split-column-expression-file ${script_absolute_dir}/data_split_col_exp.txt --source-warehouse self_test_source --target-warehouse self_test_target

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

echo ""; echo "# ======================== data split, command line, column, in file "; echo "";

clean_hdfs_testdata

${run_script} --config ${config_file} --job-type data  ${hdfs_options} --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --data-split-column-expression-file ${script_absolute_dir}/data_split_col.txt --source-warehouse self_test_source --target-warehouse self_test_target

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

echo ""; echo "# ======================== data split, command line, multi period, two column, has null data split. "; echo "";

clean_hdfs_testdata

${run_script} --config ${config_file} --job-type data  ${hdfs_options} --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122-20231123  --data-split-column c3,c4 --source-warehouse self_test_source --target-warehouse self_test_target 

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122-20231123  --source-warehouse self_test_source --target-warehouse self_test_target 

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi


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


echo ""; echo "# ======================== data-compare, hdfs, not command line, in config file "; echo "";

clean_hdfs_testdata

${run_script} --config ${config_file} --job-type data  --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --source-warehouse self_test_source_with_hdfs --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --source-warehouse self_test_source_with_hdfs --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi


echo ""; echo "# ======================== data-compare, hdfs, delete hdfs data "; echo "";

clean_hdfs_testdata

${run_script} --config ${config_file} --job-type data  ${hdfs_options_delete} --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --source-warehouse self_test_source --target-warehouse self_test_target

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

# do it again to verify

# since we ask to delete hdfs data in command line, no need to clean at outside.
# clean_hdfs_testdata

${run_script} --config ${config_file} --job-type data  ${hdfs_options_delete} --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --source-warehouse self_test_source --target-warehouse self_test_target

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

echo "migration， model-data-compare, data-split, result [pass]"

exit 0
