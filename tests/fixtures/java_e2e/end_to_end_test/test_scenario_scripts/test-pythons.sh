testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

run_result_code_overall=0

touch /tmp/hdPythonFunctions.py

echo ""
echo "########### python conversion, directory #############"
echo ""

${run_script} --config ${config_file} --job-type python --create-schema-if-not-exist true  --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script  --source-warehouse self_test_source --target-warehouse self_test_target --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "python migration, result [FAIL]"
  exit $run_result_code
fi

## verify,

# run_result_code_overall=0

for i in ` find test_scenario_scripts/python_script -type f -name *.py | grep -v expect | grep -v manual | sed 's|test_scenario_scripts/python_script/||' `;
do
  echo ""; echo " diff test_run_result/python_script/${i} test_scenario_scripts/python_script/${i}.expect "; echo "";
  diff test_run_result/python_script/${i} test_scenario_scripts/python_script/${i}.expect

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "python migration, result [FAIL], [$i]"
    run_result_code_overall=$run_result_code
  else
    echo "python migration, result [PASS], [$i]"
  fi

done

if [ $run_result_code_overall != 0 ];
then
  echo "python migration, result [FAIL]"
else
  echo "python migration, result [PASS]"
fi

echo ""
echo "########### python conversion, just one python, (would do schema.table mapping, as self_test_target current setting) #############"
echo ""

rm -rf test_run_result/python_script_one_file

${run_script} --config ${config_file} --job-type python --create-schema-if-not-exist true  --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script_one_file --include-python customer_sample_1_functions  --source-warehouse self_test_source --target-warehouse self_test_target --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "python migration, result [FAIL]"
  exit $run_result_code
fi

## verify,

echo ""
echo "-- ls test_run_result/python_script_one_file --"
echo ""

ls test_run_result/python_script_one_file

echo ""

echo "diff two file (one expect, the other unexpect)"

echo ""

# verify this file, should get expect result

echo ""; echo " diff test_run_result/python_script_one_file/customer_sample_1_functions.py test_scenario_scripts/python_script/customer_sample_1_functions.py.expect "; echo "";
diff test_run_result/python_script_one_file/customer_sample_1_functions.py test_scenario_scripts/python_script/customer_sample_1_functions.py.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "one python migration, result [FAIL]"
  run_result_code_overall=$run_result_code
else
  echo "one python migration, result [PASS]"
fi

# verify another file, should not get result

echo ""; echo " diff test_run_result/python_script_one_file/customer_sample_2_format_with_getConnection.py test_scenario_scripts/python_script/customer_sample_2_format_with_getConnection.py.expect "; echo "";
diff test_run_result/python_script_one_file/customer_sample_2_format_with_getConnection.py test_scenario_scripts/python_script/customer_sample_2_format_with_getConnection.py.expect

run_result_code=$?

if [ $run_result_code = 0 ];
then
  echo "one python migration, result [FAIL], should only convert one python script"
  run_result_code_overall=$run_result_code
else
  echo "above error is expected, ( test_run_result/python_script_one_file/customer_sample_2_format_with_getConnection.py: No such file or directory )"
  echo ""

  echo "one python migration, result [PASS]"

fi


echo ""
echo "########### python conversion, just one python, (don't do schema.table mapping, as self_test_target_no_schema_map_to_account current setting) #############"
echo ""

echo " -->  ${run_script} --config ${config_file} --job-type python --create-schema-if-not-exist true  --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script_one_file_no_schema_table_mapping --include-python customer_sample_1_functions  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account --folder-subdir "./"
 "
${run_script} --config ${config_file} --job-type python --create-schema-if-not-exist true  --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script_one_file_no_schema_table_mapping --include-python customer_sample_1_functions  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "python migration, result [FAIL]"
  exit $run_result_code
fi

## verify,

echo ""
echo "-- ls test_run_result/python_script_one_file_no_schema_table_mapping --"
echo ""

ls test_run_result/python_script_one_file_no_schema_table_mapping

echo ""
echo "check"
echo ""

# verify this file, should get expect result

echo ""; echo " diff test_run_result/python_script_one_file_no_schema_table_mapping/customer_sample_1_functions.py test_scenario_scripts/python_script/customer_sample_1_functions.py.no.schem.table.mapping.expect "; echo "";
diff test_run_result/python_script_one_file_no_schema_table_mapping/customer_sample_1_functions.py test_scenario_scripts/python_script/customer_sample_1_functions.py.no.schem.table.mapping.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "one python migration, result [FAIL]"
  run_result_code_overall=$run_result_code
else
  echo "one python migration, result [PASS]"
fi

# check common lib path,

echo ""; echo " ls -l test_run_result/python_script_one_file_no_schema_table_mapping/hdPythonFunctions.py "; echo "";
ls -l test_run_result/python_script_one_file_no_schema_table_mapping/hdPythonFunctions.py

echo ""; echo " diff -b /tmp/hdPythonFunctions.py test_run_result/python_script_one_file_no_schema_table_mapping/hdPythonFunctions.py "; echo "";

diff -b /tmp/hdPythonFunctions.py test_run_result/python_script_one_file_no_schema_table_mapping/hdPythonFunctions.py

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "one python migration, result [FAIL]"
  run_result_code_overall=$run_result_code
else
  echo "one python migration, result [PASS]"
fi

#
# all done
#

echo ""

if [ $run_result_code_overall != 0 ];
then
  echo "python migration, result [FAIL]"
else
  echo "python migration, result [PASS]"
fi

echo ""

exit $run_result_code_overall




