testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

this_script=`basename $0`

run_result_code_overall=0


echo ""
echo "################## 数据， 异常情况（传错周期列名） 测试 ##################"

echo ""
echo "################## 环境准备 ##################"

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?
if [ $run_result_code -ne 0 ];
then
  echo "negative test, model migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type data --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20231122,20231123

run_result_code=$?
if [ $run_result_code -ne 0 ];
then
  echo "negative test, data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20231122,20231123

run_result_code=$?
if [ $run_result_code -ne 0 ];
then
  echo "negative test, data migration, compare, result [fail]"
  exit $run_result_code
fi

echo ""
echo "################## 传错的列, (之前会把表的数据都删掉) ##################"

echo ""
echo "==> psql -a -d db1test_hashdata -c \"delete from csapXXX.t_datasplit where statis_date=20231123 \" "
          psql -a -d db1test_hashdata -c "delete from csapXXX.t_datasplit where statis_date=20231123 "

${run_script} --config ${config_file} --job-type data --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target  --stat-column statis_date_xxx --stat-column-value 20231122

run_result_code=$?
if [ $run_result_code -eq 0 ];
then
  echo "negative test, data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target  --stat-column statis_date --stat-column-value 20231122

run_result_code=$?
if [ $run_result_code -ne 0 ];
then
  echo "negative test, data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target  --stat-column statis_date --stat-column-value 20231123

run_result_code=$?
if [ $run_result_code -eq 0 ];
then
  echo "negative test, data migration, result [fail]"
  exit $run_result_code
fi


${run_script} --config ${config_file} --job-type compare --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target  --stat-column statis_date_xxx --stat-column-value 20231122

run_result_code=$?
if [ $run_result_code -eq 0 ];
then
  echo "negative test, data migration, result [fail]"
  exit $run_result_code
fi


#########################################################################

echo ""
echo "################## 异常情况 测试 ##################"

#########################################################################


echo ""
echo "################## 模型迁移， 异常情况 测试 ##################"


echo ""
echo "################## 环境准备 ##################"

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table csapdws.t_pk  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "negative test, model migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "negative test, model migration, result [fail]"
  exit $run_result_code
fi

echo ""
echo "################## 删除该表##################"

echo ""
echo "drop table csapXXX.t_pk & csapXXX.t_datasplit"

echo ""
echo "==> psql -a -d db1test_hashdata -c \"drop table csapXXX.t_pk\" "
          psql -a -d db1test_hashdata -c "drop table csapXXX.t_pk"

echo ""
echo "==> psql -a -d db1test_hashdata -c \"drop table csapXXX.t_datasplit\" "
          psql -a -d db1test_hashdata -c "drop table csapXXX.t_datasplit"


echo ""
echo "################## 存在的表，给一个不存在的列 ##################"

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table csapdws.t_pk  --source-warehouse self_test_source --target-warehouse self_test_target --table-distribution-column abcdefg

echo ""
echo "################## 存在的表，但不在上面list中， 给一个不存在的列 ##################"

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table csapdws.t_boundrary_data  --source-warehouse self_test_source --target-warehouse self_test_target --table-distribution-column abcdefg

echo ""
echo "################## 不存在的表 +  给一个不存在的列 ##################"

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table csapdws.t_not_exist_xxx  --source-warehouse self_test_source --target-warehouse self_test_target --table-distribution-column abcdefg

echo ""
echo "################## 不存在的表 ##################"

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table csapdws.t_not_exist_xxx  --source-warehouse self_test_source --target-warehouse self_test_target

echo ""
echo "################## 不传表参数 ##################"

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --source-warehouse self_test_source --target-warehouse self_test_target

echo ""
echo "################## 检查，应该不会出现删除的表 ##################"

for check_table_name in csapXXX.t_pk csapXXX.t_datasplit
do
    echo "";
    echo "==> psql -a -d db1test_hashdata -c \"\d ${check_table_name}\" > test_run_result/${this_script}-${check_table_name}.model.result 2>&1"
              psql -a -d db1test_hashdata -c "\d ${check_table_name}" > test_run_result/${this_script}-${check_table_name}.model.result 2>&1

    echo "";
    echo "==> diff -b test_run_result/${this_script}-${check_table_name}.model.result test_scenario_scripts/negative_test/${this_script}-${check_table_name}.model.result.expect  ";
              diff -b test_run_result/${this_script}-${check_table_name}.model.result test_scenario_scripts/negative_test/${this_script}-${check_table_name}.model.result.expect

    run_result_code=$?

    if [ $run_result_code != 0 ];
    then
      echo "negative test, model migration, result [fail]"
      run_result_code_overall=1
    else
      echo "negative test, model migration, result [pass]"
    fi
done

#########################################################################

echo ""
echo "################## 数据， 异常情况 测试 ##################"

echo ""
echo "################## 环境准备 ##################"

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table csapdws.t_pk,csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "negative test, model migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type data --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20231122

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "negative test, data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type data --include-table csapdws.t_pk  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "negative test, data migration, result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20231122

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "negative test, data migration, compare, result [fail]"
  exit $run_result_code
fi


${run_script} --config ${config_file} --job-type compare --include-table csapdws.t_pk  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "negative test, data migration, compare, result [fail]"
  exit $run_result_code
fi

echo ""
echo "################## 删除该表数据 ##################"

echo ""
echo "delete table csapXXX.t_pk & csapXXX.t_datasplit"

echo ""
echo "==> psql -a -d db1test_hashdata -c \"delete from csapXXX.t_pk\" "
          psql -a -d db1test_hashdata -c "delete from csapXXX.t_pk"

echo ""
echo "==> psql -a -d db1test_hashdata -c \"delete from csapXXX.t_datasplit\" "
          psql -a -d db1test_hashdata -c "delete from csapXXX.t_datasplit"

echo ""
echo "################## 不存在的周期 ##################"

${run_script} --config ${config_file} --job-type data --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target  --stat-column statis_date --stat-column-value 20230101

echo ""
echo "################## 错误列 ##################"

${run_script} --config ${config_file} --job-type data --include-table csapdws.t_datasplit  --source-warehouse self_test_source --target-warehouse self_test_target  --stat-column statis_date_not_exist --stat-column-value 20231122

echo ""
echo "################## 不存在的表 ##################"

${run_script} --config ${config_file} --job-type data --include-table csapdws.t_not_exist_xxx  --source-warehouse self_test_source --target-warehouse self_test_target

echo ""
echo "################## 不传参数 ##################"

${run_script} --config ${config_file} --job-type data --source-warehouse self_test_source --target-warehouse self_test_target

echo ""
echo "################## 检查，之前清掉的表应该还是空的 ##################"

for check_table_name in csapXXX.t_pk csapXXX.t_datasplit
do
    echo "";
    echo "==> psql -a -d db1test_hashdata -c \"select count(*) from ${check_table_name}\" > test_run_result/${this_script}-${check_table_name}.data.result 2>&1 "
              psql -a -d db1test_hashdata -c "select count(*) from ${check_table_name}" > test_run_result/${this_script}-${check_table_name}.data.result 2>&1

    echo "";
    echo "==> diff -b test_run_result/${this_script}-${check_table_name}.data.result test_scenario_scripts/negative_test/${this_script}-${check_table_name}.data.result.expect  ";
              diff -b test_run_result/${this_script}-${check_table_name}.data.result test_scenario_scripts/negative_test/${this_script}-${check_table_name}.data.result.expect

    run_result_code=$?

    if [ $run_result_code != 0 ];
    then
      echo "negative test, data migration, result [fail]"
      run_result_code_overall=1
    else
      echo "negative test, data migration, result [pass]"
    fi
done

#########################################################################

echo ""
echo "################## python， 异常情况 测试 ##################"

echo ""
echo "################## 环境准备 ##################"


${run_script} --config ${config_file} --job-type python --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script  --source-warehouse self_test_source --target-warehouse self_test_target --folder-subdir "./"

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "negative test, python migration, result [fail]"
  exit $run_result_code
fi

echo ""
echo "==> find test_run_result/python_script | sort > test_run_result/${this_script}-python.conversion.result"
          find test_run_result/python_script | sort  > test_run_result/${this_script}-python.conversion.result

echo "";
echo "==> diff -b test_run_result/${this_script}-python.conversion.result test_scenario_scripts/negative_test/${this_script}-python.conversion.result.expect";
          diff -b test_run_result/${this_script}-python.conversion.result test_scenario_scripts/negative_test/${this_script}-python.conversion.result.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
    echo "negative test, python migration, result [fail]"
else
    echo "negative test, python migration, result [pass]"
fi

echo ""
echo "==> rm -rf test_run_result/python_script"
          rm -rf test_run_result/python_script

echo ""
echo "################## 一个存在的python ##################"

${run_script} --config ${config_file} --job-type python --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script --source-warehouse self_test_source --target-warehouse self_test_target --folder-subdir "./" --include-python customer_sample_1_functions

echo ""
echo "################## 一个不存在的python ##################"

${run_script} --config ${config_file} --job-type python --input-folder-python test_scenario_scripts/python_script --output-folder-python test_run_result/python_script --source-warehouse self_test_source --target-warehouse self_test_target --folder-subdir "./" --include-python a_python_not_exist


echo ""
echo "==> find test_run_result/python_script | sort  > test_run_result/${this_script}-python.conversion.result2"
          find test_run_result/python_script | sort  > test_run_result/${this_script}-python.conversion.result2

echo "";
echo "==> diff -b test_run_result/${this_script}-python.conversion.result2 test_scenario_scripts/negative_test/${this_script}-python.conversion.result2.expect";
          diff -b test_run_result/${this_script}-python.conversion.result2 test_scenario_scripts/negative_test/${this_script}-python.conversion.result2.expect

run_result_code=$?

if [ $run_result_code != 0 ];
then
    echo "negative test, python migration, result [fail]"
    run_result_code_overall=1
else
    echo "negative test, python migration, result [pass]"
fi

#########################################################################

# all done

echo ""

if [ $run_result_code_overall != 0 ];
then
  echo "negative test, overall, migration, result [fail]"
else
  echo "negative test, overall, migration, result [pass]"
fi

echo ""

exit $run_result_code_overall

# 如何安全编程/如何测试各种异常场景， 才能完整覆盖到， 相关理论？

