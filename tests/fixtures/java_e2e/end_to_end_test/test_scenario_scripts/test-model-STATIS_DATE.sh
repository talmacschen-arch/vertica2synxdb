testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csaprp.tb_rp_ct_vona_busi_hand_succ_day4

this_script=`basename $0`

HOST=192.168.192.233
PORT=5432
USER=gpadmin
PASSWORD=xxxx
export PGPASSWORD=${PASSWORD}

## STATIS_DATE  (大小写)

${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

## verify,

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "\d ${table_name}" > test_run_result/${this_script}-${table_name}.result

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

## --drop-before-create 默认值 false

${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account

run_result_code=$?

# should fail as table already exist
if [ $run_result_code = 0 ];
then
  echo "model migration, result [fail]"
  exit 123
fi

## --drop-before-create : true

${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account

run_result_code=$?

# should pass
if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

echo ""
echo '======= test when "--drop-before-create rename",  existing tables are indeed renamed , by checking whether such table exist (vt2hd_)'

#
psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "drop schema csaprp cascade;"

# in in a clean state, no table to rename
${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create rename --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "\d csaprp. " > test_run_result/${this_script}-all-table.before.result

# next time, theree would have rename
${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create rename --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

## verify,

psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -c "\d csaprp. " > test_run_result/${this_script}-all-table.after.result

echo ""
echo "==> cat test_run_result/${this_script}-all-table.before.result"
          cat test_run_result/${this_script}-all-table.before.result

echo ""
echo "==> cat test_run_result/${this_script}-all-table.after.result"
          cat test_run_result/${this_script}-all-table.after.result


echo ""
echo "==> grep vt2hd_ test_run_result/${this_script}-all-table.before.result  | grep tb_rp_ct_v | grep day4"
          grep vt2hd_ test_run_result/${this_script}-all-table.before.result  | grep tb_rp_ct_v | grep day4

run_result_code=$?

if [ $run_result_code = 0 ];
then
  echo "model migration, result [fail], there should not have vt2hd_ tables"
  exit 123
fi

echo ""
echo "==> grep vt2hd_ test_run_result/${this_script}-all-table.after.result  | grep tb_rp_ct_v | grep day4"
          grep vt2hd_ test_run_result/${this_script}-all-table.after.result  | grep tb_rp_ct_v | grep day4

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail], there should  have vt2hd_ tables"
  exit $run_result_code
fi

count=`grep "vt2hd_" test_run_result/${this_script}-all-table.after.result  | grep tb_rp_ct_v | grep day4 | wc -l`

if [ $count != 5 ];
then
  echo "model migration, result [fail]"
  exit 123
fi

echo ""
echo "model migration, result [pass]"

exit 0
