testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

# it contains 0x01 in string column (this is not expected, so we call it dirty data), our default delimiter is 0x01, it would fail - org.postgresql.util.PSQLException: ERROR: extra data after last expected column

# it also contains " (one double quote) in in string column (this is ok, not dirty data, we just also test here), if using single byte printable character, previous version would fail - org.postgresql.util.PSQLException: ERROR: unterminated CSV quoted field

for table_name in public.tb_dirty_data;
do

  echo ""
  echo "--- table: $table_name ---"
  echo ""

  echo ""
  echo "# one pipeline: model, data, compare. "
  echo ""

  ${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "model migration, result [fail]"
    exit $run_result_code
  fi

  # by default, data migration would fail

  ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code -eq 0 ];
  then
    echo "data migration, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code -eq 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ##################################################
  # now using different delimiter, it should pass, with different data migration way (select, vsql, copy from)

  ############
  ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --column-value-separator  "x02"

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

    ############
  ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --column-value-separator  "|"

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ############
  ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --column-value-separator  "x02" --data-migration-way select-vsql

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ############
  ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --column-value-separator  "|" --data-migration-way select-vsql

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ############
  ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --column-value-separator  "x02" --load-with-copy-from true

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ############
  ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --column-value-separator  "|" --load-with-copy-from true

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

  run_result_code=$?

  if [ $run_result_code -ne 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi

    ############
    ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --do-replace-0x01 true

    run_result_code=$?

    if [ $run_result_code -ne 0 ];
    then
      echo "data comparison, result [fail]"
      exit $run_result_code
    fi

    ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

    run_result_code=$?

    if [ $run_result_code -ne 0 ];
    then
      echo "data comparison, result [fail]"
      exit $run_result_code
    fi

    ############
    ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --do-replace-0x01 true --data-migration-way select-vsql

    run_result_code=$?

    if [ $run_result_code -ne 0 ];
    then
      echo "data comparison, result [fail]"
      exit $run_result_code
    fi

    ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

    run_result_code=$?

    if [ $run_result_code -ne 0 ];
    then
      echo "data comparison, result [fail]"
      exit $run_result_code
    fi

    ############
    ${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --do-replace-0x01 true --load-with-copy-from true

    run_result_code=$?

    if [ $run_result_code -ne 0 ];
    then
      echo "data comparison, result [fail]"
      exit $run_result_code
    fi

    ${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

    run_result_code=$?

    if [ $run_result_code -ne 0 ];
    then
      echo "data comparison, result [fail]"
      exit $run_result_code
    fi

done

echo "migration， model-data-compare, result [pass]"

exit 0