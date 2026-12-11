testenv_init_script/test-init-drop-create-db.sh

script_absolute_path=$(readlink -f $0)
script_absolute_dir=`dirname ${script_absolute_path}`

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csapdws.t_datasplit

run_result_code=0

echo ""; echo "migration， model-data-compare, data-split, csapdws.t_datasplit --> cspXXX.t_datasplit"; echo "";

echo ""; echo "# init, model. "; echo "";

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

echo ""; echo "# data split, command line, column expression, in file "; echo "";

${run_script} --config ${config_file} -job-type data --data-migration-way select-vsql --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --data-split-column-expression-file ${script_absolute_dir}/data_split_col_exp.txt --source-warehouse self_test_source --target-warehouse self_test_target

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

echo ""; echo "# data split, command line, column, in file "; echo "";

${run_script} --config ${config_file} -job-type data --data-migration-way select-vsql --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --data-split-column-expression-file ${script_absolute_dir}/data_split_col.txt --source-warehouse self_test_source --target-warehouse self_test_target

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

echo ""; echo "# data split, command line, multi period, two column, has null data split. "; echo "";

${run_script} --config ${config_file} -job-type data --data-migration-way select-vsql --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122-20231123  --data-split-column c3,c4 --source-warehouse self_test_source --target-warehouse self_test_target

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

echo ""; echo "# data split, command line, two column. "; echo "";

${run_script} --config ${config_file} -job-type data --data-migration-way select-vsql --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --data-split-column c3,c4 --source-warehouse self_test_source --target-warehouse self_test_target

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

echo ""; echo "# data split, command line, multi period, one column, has null data split. "; echo "";

${run_script} --config ${config_file} -job-type data --data-migration-way select-vsql --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122-20231123  --data-split-column c4 --source-warehouse self_test_source --target-warehouse self_test_target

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

echo ""; echo "# data split, command line, one column, has null data split. "; echo "";

${run_script} --config ${config_file} -job-type data --data-migration-way select-vsql --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --data-split-column c4 --source-warehouse self_test_source --target-warehouse self_test_target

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

echo ""; echo "# data split, command line, two column. "; echo "";

${run_script} --config ${config_file} -job-type data --data-migration-way select-vsql --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --data-split-column c3,c4 --source-warehouse self_test_source --target-warehouse self_test_target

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


echo ""; echo "# data split, command line, one column. "; echo "";

${run_script} --config ${config_file} -job-type data --data-migration-way select-vsql --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --data-split-column c3 --source-warehouse self_test_source --target-warehouse self_test_target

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


echo ""; echo "# basic. "; echo "";

${run_script} --config ${config_file} -job-type data --data-migration-way select-vsql --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122  --source-warehouse self_test_source --target-warehouse self_test_target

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

echo ""; echo "# data/compare: period. "; echo "";

${run_script} --config ${config_file} -job-type data --data-migration-way select-vsql --include-table ${table_name} --stat-column statis_date --stat-column-value 20231122-20231123 --source-warehouse self_test_source --target-warehouse self_test_target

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


echo "migration， model-data-compare, data-split, result [pass]"

exit 0
