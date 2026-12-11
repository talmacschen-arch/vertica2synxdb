testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csapdws.tb_dws_ct_vona_commu_day
table_name_2=csapdws.tb_dws_ct_vona_commu_day_2

echo ""
echo "# one pipeline: model, data, compare. csapdws.tb_dws_ct_vona_commu_day --> cspXXX.tb_dws_ct_vona_commu_day"
echo ""

# model

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name},${table_name_2}  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

# data: data range

${run_script} --config ${config_file} --job-type data --include-table ${table_name},${table_name_2} --stat-column statis_date --stat-column-value 20231101,20230929-20230930,20231102  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name},${table_name_2} --stat-column statis_date --stat-column-value 20231101,20230929-20230930,20231102  --compare-lastN 5 --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi

echo "migration， model-data-compare, result [pass]"