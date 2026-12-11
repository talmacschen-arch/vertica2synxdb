testenv_init_script/test-init-drop-create-db.sh

script_absolute_path=$(readlink -f $0)
script_absolute_dir=`dirname ${script_absolute_path}`

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csapdws.t_datasplit

run_result_code=0

echo ""; echo "migration， model-data-compare, data-extra-where-condition, csapdws.t_datasplit --> cspXXX.t_datasplit"; echo "";

echo ""; echo "# init, model. "; echo "";

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

echo ""; echo "# data-extra-where-condition, command line, column expression (simple value), in file "; echo "";

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20231122  --data-where-extra-expression-file ${script_absolute_dir}/data_extra_where_cond_1.txt

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20231122  --data-where-extra-expression-file ${script_absolute_dir}/data_extra_where_cond_1.txt

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi


echo ""; echo "# data-extra-where-condition, command line, column expression (value having ''), in file "; echo "";

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20231123  --data-where-extra-expression-file ${script_absolute_dir}/data_extra_where_cond_2.txt

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20231123  --data-where-extra-expression-file ${script_absolute_dir}/data_extra_where_cond_2.txt

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi


echo "migration， model-data-compare, data-extra-where-condition, result [pass]"

exit 0
