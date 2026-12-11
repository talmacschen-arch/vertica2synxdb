echo ""
echo "======================================> Test Env Cleanup and Prepare <==================================="
echo ""

testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csapdws.tb_dws_ct_vona_commu_day_nopart
target_table_name=csapXXX.tb_dws_ct_vona_commu_day_nopart

this_script=`basename $0`

HOST=192.168.192.233
PORT=5432
USER=gpadmin
PASSWORD=xxxx
export PGPASSWORD=${PASSWORD}

echo ""
echo "======================================> demo, start, `date` <==================================="
echo ""

echo ""
echo "# demo, one data migration full pipeline (model --> data --> comparison)"
echo ""

echo ""
echo "====================================== demo, model migration ======================================"
echo ""

echo ""
echo "====================================== specify table-partition-column ======================================"
echo ""

${run_script} --config ${config_file} --job-type model --include-table ${table_name}  --create-schema-if-not-exist true --drop-before-create true --source-warehouse self_test_source --target-warehouse self_test_target_4x --table-partition-column statis_date

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi


psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -a -c "\d ${target_table_name}" > test_run_result/${this_script}-${table_name}.result

echo ""; echo " diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.specify.part.col.result.expect  "; echo "";

diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.specify.part.col.result.expect

diff_result_code=$?

if [ $diff_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $diff_result_code
fi

echo ""
echo "====================================== ignore, specify table-partition-column ======================================"
echo ""

${run_script} --config ${config_file} --job-type model --include-table ${table_name}  --create-schema-if-not-exist true --drop-before-create true --source-warehouse self_test_source --target-warehouse self_test_target_4x --table-partition-column statis_date --behavior-option-table-create-ignore-specify-partition-column true

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi


psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -a -c "\d ${target_table_name}" > test_run_result/${this_script}-${table_name}.result

echo ""; echo " diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.ignore.part.col.result.expect  "; echo "";

diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.ignore.part.col.result.expect

diff_result_code=$?

if [ $diff_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $diff_result_code
fi


echo ""
echo "------------------------------------> demo, model migration, result [PASS] <------------------------------------"
echo ""

echo ""
echo "====================================== create again, specify table-partition-column ======================================"
echo ""

${run_script} --config ${config_file} --job-type model --include-table ${table_name}  --create-schema-if-not-exist true --drop-before-create true --source-warehouse self_test_source --target-warehouse self_test_target_4x --table-partition-column statis_date

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

echo ""
echo "====================================== demo, data migration ======================================"
echo ""

echo ""
echo "====================================== data clean, drop partition way ======================================"
echo ""

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target_4x

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

echo ""
echo "====================================== data clean, add partition then truncate partition way ======================================"
echo ""

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target_4x --behavior-option-data-migration-clean-with-trunc-partition true

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target_4x --behavior-option-data-migration-clean-with-trunc-partition true > temp1.out 2>&1

grep -i "add_partition" temp1.out

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail], not see: add_partition"
  exit $run_result_code
fi

grep -i "truncate partition" temp1.out

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail], not see: truncate partition"
  exit $run_result_code
fi

echo ""
echo "------------------------------------> demo, data migration, result [PASS] <------------------------------------"
echo ""

echo ""
echo "====================================== demo, data comparison ======================================"
echo ""

echo ""
echo "====================================== data comparison, table name ======================================"
echo ""

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target_4x

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi

echo ""
echo "====================================== data comparison, use sub partition table name ======================================"
echo ""

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target_4x --behavior-option-use-child-partition-table-name true

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target_4x --behavior-option-use-child-partition-table-name true > temp1.out 2>&1

grep -i "_1_prt_p_" temp1.out

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail], not see: _1_prt_p_"
  exit $run_result_code
fi

echo ""
echo "------------------------------------> demo, data comparison, result [PASS] <------------------------------------"
echo ""


echo ""
echo "======================================> demo, end, `date`, [PASS] <==================================="
echo ""
