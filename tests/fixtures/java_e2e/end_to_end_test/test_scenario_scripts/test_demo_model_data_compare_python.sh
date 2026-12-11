echo ""
echo "======================================> Test Env Cleanup and Prepare <==================================="
echo ""

testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csapdws.tb_dws_ct_vona_commu_day

echo ""
echo "======================================> demo, start, `date` <==================================="
echo ""

echo ""
echo "# demo, one data migration full pipeline (model --> data --> comparison)"
echo ""

echo ""
echo "====================================== demo, model migration ======================================"
echo ""

${run_script} --config ${config_file} --job-type model --include-table ${table_name}  --create-schema-if-not-exist true --drop-before-create true --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

echo ""
echo "------------------------------------> demo, model migration, result [PASS] <------------------------------------"
echo ""

echo ""
echo "====================================== demo, data migration ======================================"
echo ""

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

echo ""
echo "------------------------------------> demo, data migration, result [PASS] <------------------------------------"
echo ""

echo ""
echo "====================================== demo, data comparison ======================================"
echo ""

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi

echo ""
echo "------------------------------------> demo, data comparison, result [PASS] <------------------------------------"
echo ""

echo ""
echo "====================================== demo, python migration ======================================"
echo ""

touch /tmp/hdPythonFunctions.py

echo ""
echo "########### python conversion, just one python, (would do schema.table mapping, as self_test_target current setting) #############"
echo ""

rm -rf test_run_result/python_script_one_file

${run_script} --config ${config_file} --job-type python --include-python sp_dws_ct_vona_call_day  --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script_one_file --create-schema-if-not-exist true  --source-warehouse self_test_source --target-warehouse self_test_target --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "python migration, result [FAIL]"
  exit $run_result_code
fi


echo ""; echo " diff test_run_result/python_script_one_file/sp_dws_ct_vona_call_day.py test_scenario_scripts/python_script/sp_dws_ct_vona_call_day.py.expect "; echo "";
diff test_run_result/python_script_one_file/sp_dws_ct_vona_call_day.py test_scenario_scripts/python_script/sp_dws_ct_vona_call_day.py.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "python migration, result [FAIL]"
  exit $run_result_code
fi

echo ""
echo "------------------------------------> demo, python migration, result [PASS] <------------------------------------"
echo ""

# todo: should we move this added no collate C to a new script, so not mix with demo script

echo ""
echo "# extra test: not add collate C, on command line"
echo ""

${run_script} --config ${config_file} --job-type model --include-table ${table_name}  --create-schema-if-not-exist true --drop-before-create true --source-warehouse self_test_source --target-warehouse self_test_target --do-add-collateC false

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target --do-add-collateC false

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi


rm -rf test_run_result/python_script_one_file

${run_script} --config ${config_file} --job-type python --include-python sp_dws_ct_vona_call_day  --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script_one_file --create-schema-if-not-exist true  --source-warehouse self_test_source --target-warehouse self_test_target --folder-subdir "./" --do-add-collateC false

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "python migration, result [FAIL]"
  exit $run_result_code
fi


echo ""; echo " diff test_run_result/python_script_one_file/sp_dws_ct_vona_call_day.py test_scenario_scripts/python_script/sp_dws_ct_vona_call_day.py.no.collateC.expect "; echo "";
diff test_run_result/python_script_one_file/sp_dws_ct_vona_call_day.py test_scenario_scripts/python_script/sp_dws_ct_vona_call_day.py.no.collateC.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "python migration, result [FAIL]"
  exit $run_result_code
fi


echo ""
echo "# extra test: not add collate C, in target warehouse of config file"
echo ""


${run_script} --config ${config_file} --job-type model --include-table ${table_name}  --create-schema-if-not-exist true --drop-before-create true --source-warehouse self_test_source --target-warehouse self_test_target_no_collateC

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target_no_collateC

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi


rm -rf test_run_result/python_script_one_file

${run_script} --config ${config_file} --job-type python --include-python sp_dws_ct_vona_call_day  --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script_one_file --create-schema-if-not-exist true  --source-warehouse self_test_source --target-warehouse self_test_target_no_collateC  --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "python migration, result [FAIL]"
  exit $run_result_code
fi


echo ""; echo " diff test_run_result/python_script_one_file/sp_dws_ct_vona_call_day.py test_scenario_scripts/python_script/sp_dws_ct_vona_call_day.py.no.collateC.expect "; echo "";
diff test_run_result/python_script_one_file/sp_dws_ct_vona_call_day.py test_scenario_scripts/python_script/sp_dws_ct_vona_call_day.py.no.collateC.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "python migration, result [FAIL]"
  exit $run_result_code
fi


echo ""
echo "======================================> demo, end, `date`, [PASS] <==================================="
echo ""