testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csapdws.tb_dws_ct_vona_commu_day

migrate_data_then_compare()
{
  target_warehosue=$1


  ${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse $target_warehosue

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data migration, result [fail]"
    exit $run_result_code
  fi

  ${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse $target_warehosue

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "data comparison, result [fail]"
    exit $run_result_code
  fi
}

echo ""
echo "# one pipeline: model, data, compare. csapdws.tb_dws_ct_vona_commu_day --> cspXXX.tb_dws_ct_vona_commu_day"
echo ""

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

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

echo ""
echo "# NO_PARTITION_COLUMN, one pipeline: model, data, compare. csapdws.tb_dws_ct_vona_commu_day --> cspXXX.tb_dws_ct_vona_commu_day"
echo ""


${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --table-partition-column no_partition_column

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

migrate_data_then_compare "self_test_target"

echo ""
echo "# DISTRIBUTED_REPLICATED, one pipeline: model, data, compare. csapdws.tb_dws_ct_vona_commu_day --> cspXXX.tb_dws_ct_vona_commu_day"
echo ""


${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --table-distribution-column DISTRIBUTED_REPLICATED

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

migrate_data_then_compare "self_test_target"


echo ""
echo "# DISTRIBUTED_RANDOMLY, one pipeline: model, data, compare. csapdws.tb_dws_ct_vona_commu_day --> cspXXX.tb_dws_ct_vona_commu_day"
echo ""

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --table-distribution-column DISTRIBUTED_RANDOMLY

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

migrate_data_then_compare "self_test_target"

echo " # "
echo " # test with workaround: issue-2484 "
echo " # "

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --workaround-list issue-2484  --source-warehouse self_test_source --target-warehouse self_test_target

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


echo ""
echo "# has schema map (in v2h.json, schema xx1-->yy1), no schema map to account (self_test_target_no_schema_map_to_account). xx1.tb_dws_ct_vona_commu_day --> yy1.tb_dws_ct_vona_commu_day"
echo ""

table_name=xx1.tb_dws_ct_vona_commu_day


${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi

echo "#"
echo "# no schema map, no schema map to account. csapdws.tb_dws_ct_vona_commu_day --> csapdws.tb_dws_ct_vona_commu_day"
echo "#"

table_name=csapdws.tb_dws_ct_vona_commu_day

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name} --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data comparison, result [fail]"
  exit $run_result_code
fi

## newly added, table orientation: column

echo ""
echo "# one pipeline: model, data, compare. csapdws.tb_dws_ct_vona_commu_day --> cspXXX.tb_dws_ct_vona_commu_day"
echo ""

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --orientation column

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

migrate_data_then_compare "self_test_target"

echo ""
echo "# NO_PARTITION_COLUMN, one pipeline: model, data, compare. csapdws.tb_dws_ct_vona_commu_day --> cspXXX.tb_dws_ct_vona_commu_day"
echo ""


${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --table-partition-column no_partition_column --orientation column

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

migrate_data_then_compare "self_test_target"

echo ""
echo "# DISTRIBUTED_REPLICATED, one pipeline: model, data, compare. csapdws.tb_dws_ct_vona_commu_day --> cspXXX.tb_dws_ct_vona_commu_day"
echo ""


${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --table-distribution-column DISTRIBUTED_REPLICATED --orientation column

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

migrate_data_then_compare "self_test_target"


echo ""
echo "# DISTRIBUTED_RANDOMLY, one pipeline: model, data, compare. csapdws.tb_dws_ct_vona_commu_day --> cspXXX.tb_dws_ct_vona_commu_day"
echo ""

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target --table-distribution-column DISTRIBUTED_RANDOMLY --orientation column

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

migrate_data_then_compare "self_test_target"

echo "migration， model-data-compare, result [pass]"