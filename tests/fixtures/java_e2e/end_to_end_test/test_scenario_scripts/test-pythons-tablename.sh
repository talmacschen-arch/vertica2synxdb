testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

run_result_code_overall=0

echo ""
echo "########### python table name got #############"
echo ""

#${run_script} --config ${config_file} --job-type python --create-schema-if-not-exist true  --job-subtype tablename --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script  --source-warehouse self_test_source --target-warehouse self_test_target --folder-subdir "./" --debug-tablename true
${run_script} --config ${config_file} --job-type python --create-schema-if-not-exist true  --job-subtype tablename --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script  --source-warehouse self_test_source --target-warehouse self_test_target --folder-subdir "./" --debug-tablename true --include-python customer_sample_2_format_with_getConnection_at_subsubdir

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "python get table name, result [fail]"
  exit $run_result_code
fi

#for i in ` find test_scenario_scripts/python_script -type f -name *.py  | grep dirdir1 | grep -v expect  | sed 's|test_scenario_scripts/python_script/||' `;
for i in ` find test_scenario_scripts/python_script -type f -name *.py  | grep dirdir1 | grep -v expect  | grep customer_sample_2_format_with_getConnection_at_subsubdir | sed 's|test_scenario_scripts/python_script/||' `;
do
  echo ""; echo " diff test_run_result/python_script/${i}.tablename.list test_scenario_scripts/python_script/${i}.tablename.list.expect "; echo "";
  diff test_run_result/python_script/${i}.tablename.list test_scenario_scripts/python_script/${i}.tablename.list.expect

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "python get table name, result [fail], [$i]"
    run_result_code_overall=$run_result_code
  else
    echo "python get table name, result [pass], [$i]"
  fi

done


#
# all done
#

echo ""

if [ $run_result_code_overall != 0 ];
then
  echo "python migration, result [fail]"
else
  echo "python migration, result [pass]"
fi

echo ""

exit $run_result_code_overall




