testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csapdws.tb_dws_ct_vona_commu_day
target_table_name=tb_dws_new_ct_vona_commu_day_abc
target_table_fullname=csapXXX.tb_dws_new_ct_vona_commu_day_abc

this_script=`basename $0`

HOST=192.168.192.233
PORT=5432
USER=gpadmin
PASSWORD=xxxx
export PGPASSWORD=${PASSWORD}

echo ""
echo "# one pipeline: model, data, compare. different table name: csapdws.tb_dws_ct_vona_commu_day --> cspXXX.tb_dws_new_ct_vona_commu_day_abc"
echo ""

# model

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --target-table ${target_table_name}

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

echo ""
echo "# check different name table shows up, and contains 0 row. we check this in case in case target-table-name does not take effect, and it still goes same table name way"
echo ""

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "select count(*) from ${target_table_fullname}" > test_run_result/${this_script}-${target_table_fullname}.result

echo ""; echo " diff -b test_run_result/${this_script}-${target_table_fullname}.result test_scenario_scripts/output-data-online/${this_script}-${target_table_fullname}.result.0row.expect  "; echo "";
diff -b test_run_result/${this_script}-${target_table_fullname}.result test_scenario_scripts/output-data-online/${this_script}-${target_table_fullname}.result.0row.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

# model again, to double check if it drop the target table

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --target-table ${target_table_name}

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

# data

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target --target-table ${target_table_name}

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

# compare

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target --target-table ${target_table_name}

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi


echo ""
echo "# check different name table contains expected rows. we check this in case in case target-table-name does not take effect, and it still goes same table name way"
echo ""


psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "select count(*) from ${target_table_fullname}" > test_run_result/${this_script}-${target_table_fullname}.result

echo ""; echo " diff -b test_run_result/${this_script}-${target_table_fullname}.result test_scenario_scripts/output-data-online/${this_script}-${target_table_fullname}.result.100row.expect  "; echo "";
diff -b test_run_result/${this_script}-${target_table_fullname}.result test_scenario_scripts/output-data-online/${this_script}-${target_table_fullname}.result.100row.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi


echo "migration， model-data-compare, result [pass]"
