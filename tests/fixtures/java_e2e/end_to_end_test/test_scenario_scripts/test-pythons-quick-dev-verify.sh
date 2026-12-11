testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

run_result_code_overall=0

touch /tmp/hdPythonFunctions.py

echo ""
echo "########### python conversion, just one python, (would do schema.table mapping, as self_test_target current setting) #############"
echo ""

rm -rf test_run_result/python_script_one_file

${run_script} --config ${config_file} --job-type python --create-schema-if-not-exist true  --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script_one_file --include-python sp_dws_ct_vona_call_day  --source-warehouse self_test_source --target-warehouse self_test_target --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "python migration, result [FAIL]"
  exit $run_result_code
fi

# verify this file, should get expect result

echo ""; echo " diff test_run_result/python_script_one_file/sp_dws_ct_vona_call_day.py test_scenario_scripts/python_script/sp_dws_ct_vona_call_day.py.expect "; echo "";
diff test_run_result/python_script_one_file/sp_dws_ct_vona_call_day.py test_scenario_scripts/python_script/sp_dws_ct_vona_call_day.py.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "one python migration, result [FAIL]"
  run_result_code_overall=$run_result_code
else
  echo "one python migration, result [PASS]"
fi
