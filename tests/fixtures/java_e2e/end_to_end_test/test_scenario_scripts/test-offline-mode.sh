testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

run_result_code_overall=0

echo ""
echo "################## normal ##################"
echo ""

# table name

${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --mode offline --input-folder-model test_scenario_scripts/input-model-offline --output-folder-model test_run_result/output-model-offline --source-warehouse self_test_source --target-warehouse self_test_target --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model offline migration, result [fail]"
  exit $run_result_code
fi

## verify,

for i in ` ls test_scenario_scripts/input-model-offline/ | grep -v expect `;
do
  echo ""; echo " diff test_run_result/output-model-offline/${i} test_scenario_scripts/input-model-offline/${i}.expect "; echo "";
  diff test_run_result/output-model-offline/${i} test_scenario_scripts/input-model-offline/${i}.expect

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "model offline migration, result [fail], [$i]"
    run_result_code_overall=$run_result_code
  else
    echo "model offline migration result [pass], [$i]"
  fi

done


echo ""
echo "################## specify distribution key ##################"
echo ""


${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --mode offline --input-folder-model test_scenario_scripts/input-model-offline --output-folder-model test_run_result/output-model-offline-dist-column  --source-warehouse self_test_source --target-warehouse self_test_target --table-distribution-column yyy --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model offline migration, result [fail]"
  exit $run_result_code
fi

## verify,

for i in ` ls test_scenario_scripts/input-model-offline/ | grep -v expect `;
do
  echo ""; echo " diff test_run_result/output-model-offline-dist-column/${i} test_scenario_scripts/input-model-offline/${i}.dist.column.expect "; echo "";
  diff test_run_result/output-model-offline-dist-column/${i} test_scenario_scripts/input-model-offline/${i}.dist.column.expect

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "model offline migration, result [fail], [$i]"
    run_result_code_overall=$run_result_code
  else
    echo "model offline migration result [pass], [$i]"
  fi

done



echo ""
echo "################## specify partition key ##################"
echo ""


${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --mode offline --input-folder-model test_scenario_scripts/input-model-offline --output-folder-model test_run_result/output-model-offline-partition-column  --source-warehouse self_test_source --target-warehouse self_test_target --table-partition-column statis_year --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model offline migration, result [fail]"
  exit $run_result_code
fi

## verify,

for i in ` ls test_scenario_scripts/input-model-offline/ | grep -v expect `;
do
  echo ""; echo " diff test_run_result/output-model-offline-partition-column/${i} test_scenario_scripts/input-model-offline/${i}.partition.column.expect "; echo "";
  diff test_run_result/output-model-offline-partition-column/${i} test_scenario_scripts/input-model-offline/${i}.partition.column.expect

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "model offline migration, result [fail], [$i]"
    run_result_code_overall=$run_result_code
  else
    echo "model offline migration result [pass], [$i]"
  fi

done


echo ""
echo "################## specify DON't create partition key ##################"
echo ""


${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --mode offline --input-folder-model test_scenario_scripts/input-model-offline --output-folder-model test_run_result/output-model-offline-no-partition-column  --source-warehouse self_test_source --target-warehouse self_test_target --table-partition-column no_partition_column --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model offline migration, result [fail]"
  exit $run_result_code
fi

## verify,

for i in ` ls test_scenario_scripts/input-model-offline/ | grep -v expect `;
do
  echo ""; echo " diff test_run_result/output-model-offline-no-partition-column/${i} test_scenario_scripts/input-model-offline/${i}.no.partition.column.expect "; echo "";
  diff test_run_result/output-model-offline-no-partition-column/${i} test_scenario_scripts/input-model-offline/${i}.no.partition.column.expect

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "model offline migration, result [fail], [$i]"
    run_result_code_overall=$run_result_code
  else
    echo "model offline migration result [pass], [$i]"
  fi

done

echo ""
echo "################## specify DISTRIBUTED REPLICATED  ##################"
echo ""


${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --mode offline --input-folder-model test_scenario_scripts/input-model-offline --output-folder-model test_run_result/output-model-DISTRIBUTED_REPLICATED  --source-warehouse self_test_source --target-warehouse self_test_target --table-distribution-column DISTRIBUTED_REPLICATED --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model offline migration, result [fail]"
  exit $run_result_code
fi

## verify,

for i in ` ls test_scenario_scripts/input-model-offline/ | grep -v expect `;
do
  echo ""; echo " diff test_run_result/output-model-DISTRIBUTED_REPLICATED/${i} test_scenario_scripts/input-model-offline/${i}.DISTRIBUTED_REPLICATED.column.expect "; echo "";
  diff test_run_result/output-model-DISTRIBUTED_REPLICATED/${i} test_scenario_scripts/input-model-offline/${i}.DISTRIBUTED_REPLICATED.column.expect

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "model offline migration, result [fail], [$i]"
    run_result_code_overall=$run_result_code
  else
    echo "model offline migration result [pass], [$i]"
  fi

done



echo ""
echo "################## specify DISTRIBUTED RANDOMLY  ##################"
echo ""


${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --mode offline --input-folder-model test_scenario_scripts/input-model-offline --output-folder-model test_run_result/output-model-DISTRIBUTED_RANDOMLY  --source-warehouse self_test_source --target-warehouse self_test_target --table-distribution-column DISTRIBUTED_RANDOMLY --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model offline migration, result [fail]"
  exit $run_result_code
fi

## verify,

for i in ` ls test_scenario_scripts/input-model-offline/ | grep -v expect `;
do
  echo ""; echo " diff test_run_result/output-model-DISTRIBUTED_RANDOMLY/${i} test_scenario_scripts/input-model-offline/${i}.DISTRIBUTED_RANDOMLY.column.expect "; echo "";
  diff test_run_result/output-model-DISTRIBUTED_RANDOMLY/${i} test_scenario_scripts/input-model-offline/${i}.DISTRIBUTED_RANDOMLY.column.expect

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "model offline migration, result [fail], [$i]"
    run_result_code_overall=$run_result_code
  else
    echo "model offline migration result [pass], [$i]"
  fi

done


echo ""
echo "################## schema map ##################"
echo ""

# table name

${run_script}  --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --mode offline --input-folder-model test_scenario_scripts/input-model-offline --output-folder-model test_run_result/output-model-offline-no-schema-map --source-warehouse self_test_source --target-warehouse self_test_target_no_schema_map_to_account --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model offline migration, result [fail]"
  exit $run_result_code
fi

## verify,

for i in ` ls test_scenario_scripts/input-model-offline/ | grep -v expect `;
do
  echo ""; echo " diff test_run_result/output-model-offline-no-schema-map/${i} test_scenario_scripts/input-model-offline/${i}.no.schema.map.expect "; echo "";
  diff test_run_result/output-model-offline-no-schema-map/${i} test_scenario_scripts/input-model-offline/${i}.no.schema.map.expect

  run_result_code=$?

  if [ $run_result_code != 0 ];
  then
    echo "model offline migration, result [fail], [$i]"
    run_result_code_overall=$run_result_code
  else
    echo "model offline migration result [pass], [$i]"
  fi

done



# all done

echo ""

if [ $run_result_code_overall != 0 ];
then
  echo "model offline migration, result [fail]"
else
  echo "model offline migration, result [pass]"
fi

echo ""

exit $run_result_code_overall

