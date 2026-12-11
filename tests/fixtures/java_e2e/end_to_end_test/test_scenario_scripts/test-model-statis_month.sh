testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csaprp.tb_rp_ct_vona_busi_hand_succ_day3
target_table_name=csapXXX.tb_rp_ct_vona_busi_hand_succ_day3

this_script=`basename $0`

HOST=192.168.192.233
PORT=5432
USER=gpadmin
PASSWORD=xxxx
export PGPASSWORD=${PASSWORD}

## statis_month 

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --drop-before-create true

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

## verify,

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "\d ${target_table_name}" > test_run_result/${this_script}-${table_name}.result

echo ""; echo " diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.result.expect  "; echo "";
diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.result.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
else
  echo "model migration, result [pass]"
fi

## statis_month

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --drop-before-create true --orientation column

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

## verify,

# \d for column table, does not show compression etc options, \d+ does show, so add \d+ too

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "\d ${target_table_name}" > test_run_result/${this_script}-${table_name}.result

echo ""; echo " diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.column.result.expect  "; echo "";
diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.column.result.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
else
  echo "model migration, result [pass]"
fi

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "\d+ ${target_table_name}" > test_run_result/${this_script}-${table_name}.result

echo ""; echo " diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.column.detail.result.expect  "; echo "";
diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-model-online/${this_script}-${table_name}.column.detail.result.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
else
  echo "model migration, result [pass]"
fi

exit $run_result_code
