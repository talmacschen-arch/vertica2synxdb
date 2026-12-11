testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

for table_name in csapdws.t_boundrary_data;
do

  echo ""
  echo "--- table: $table_name ---"
  echo ""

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

  ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data migration, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  # vsql way

  ${run_script} --config ${config_file} --job-type data --data-migration-way select-vsql  --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data migration, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  # add a few more compare check type
  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --compare-do-total-row-count-if-count-a-column false

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --compare-type count

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --compare-algorithm sum

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --compare-type specificColumn --compare-column c2

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --compare-type specificColumn --compare-column c2 --compare-algorithm sum

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

done


echo "migration， model-data-compare, result [pass]"

exit 0