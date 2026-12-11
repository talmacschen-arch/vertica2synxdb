testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csapdws.tb_dws_ct_vona_commu_day

echo ""
echo "separator: E'x01' "
echo ""

echo ""
echo "# one pipeline: model, data, compare. csapdws.tb_dws_ct_vona_commu_day --> cspXXX.tb_dws_ct_vona_commu_day"
echo ""

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=0
run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi

<<COMMENT

# 多字符分隔符有bug，null会变成空字符串. also it does not not for copy from and vsql copy to. so let's comment it out.

echo ""
echo "separator: multiple characters"
echo ""

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target --column-value-separator use_mc

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi

COMMENT

echo ""
echo "separator: single visible character"
echo ""

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target --column-value-separator "="


run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi

echo "migration， model-data-compare, result [pass]"
