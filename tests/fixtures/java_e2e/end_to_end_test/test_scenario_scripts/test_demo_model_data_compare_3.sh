echo ""
echo "======================================> Test Env Cleanup and Prepare <==================================="
echo ""

testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json


this_script=`basename $0`

HOST=192.168.192.233
PORT=5432
USER=gpadmin
PASSWORD=xxxx
export PGPASSWORD=${PASSWORD}

check_run_result_code()
{
    run_result_code=$1

    if [ $run_result_code != 0 ];
    then
      echo "model migration, result [fail]"
      exit $run_result_code
    fi
}

check_run_result_code_expect_fail()
{
    run_result_code=$1

    if [ $run_result_code = 0 ];
    then
      echo "model migration, result [fail]"
      exit $run_result_code
    fi
}

check_total_row_count()
{

    psql -h ${HOST} -p ${PORT} -U ${USER} -d db1test_hashdata -a -c "select count(*) from ${target_table_name}" > test_run_result/${this_script}-${table_name}.result

    echo ""; echo " diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-data-online/${this_script}-${table_name}.4rows.expect  "; echo "";

    diff test_run_result/${this_script}-${table_name}.result test_scenario_scripts/output-data-online/${this_script}-${table_name}.4rows.expect

    diff_result_code=$?

    if [ $diff_result_code != 0 ];
    then
      echo "model migration, result [fail]"
      exit $diff_result_code
    fi

}

check_message()
{
  run_result_file=$1
#  expect_message_array=$2
#  unexpected_message_array=$3

  for expect_message in "${expect_message_array[@]}"
  do
    echo "--check expect: [${expect_message}]"

    grep "${expect_message}" ${run_result_file}

    if [ $? != 0 ];
    then
      echo "expect message [${expect_message}] not found"
      exit 1
    fi
  done

  for unexpected_message in "${unexpected_message_array[@]}"
  do
    echo "--check unexpect: [${unexpected_message}]"

    grep "${unexpected_message}" ${run_result_file}

    if [ $? == 0 ];
    then
      echo "unexpected message [${unexpected_message}] found"
      exit 1
    fi
  done

}


echo ""
echo "======================================> some negative value check, start, `date` <==================================="
echo ""


table_name=csapdws.t_year_month_day_part_m

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 202309
    check_run_result_code_expect_fail $?
${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 2023
    check_run_result_code_expect_fail $?

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_month --stat-column-value 20230922
    check_run_result_code_expect_fail $?
${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_month --stat-column-value 2023
    check_run_result_code_expect_fail $?

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_year --stat-column-value 20230922
    check_run_result_code_expect_fail $?
${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_year --stat-column-value 202309
    check_run_result_code_expect_fail $?

echo ""
echo "======================================> table partition on statis_month, migration data on statis_date, start, `date` <==================================="
echo ""


table_name=csapdws.t_year_month_day_part_m
target_table_name=csapXXX.t_year_month_day_part_m

${run_script} --config ${config_file} --job-type model --include-table ${table_name}  --create-schema-if-not-exist true --drop-before-create true --source-warehouse self_test_source --target-warehouse self_test_target

check_run_result_code $?

echo "migrate all table data on partition column statis_month"

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_month --stat-column-value 202309

check_run_result_code $?

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_month --stat-column-value 202310

check_run_result_code $?

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_month --stat-column-value 202410

check_run_result_code $?

check_total_row_count

echo "migration data on statis_date"

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("select add_partition('csapXXX.t_year_month_day_part_m', '202309')" "delete from csapXXX.t_year_month_day_part_m  where ( statis_date = '20230922' ) and ( statis_month = '202309' )")

unexpected_message_array=("drop_partition" )

check_message  temp1.out

# --behavior-option-data-migration-clean-with-trunc-partition

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("select add_partition('csapXXX.t_year_month_day_part_m', '202309')" "delete from csapXXX.t_year_month_day_part_m  where ( statis_date = '20230922' ) and ( statis_month = '202309' )")

unexpected_message_array=("drop_partition" "truncate partition")

check_message  temp1.out

# --behavior-option-use-child-partition-table-name true

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true --behavior-option-use-child-partition-table-name true

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true --behavior-option-use-child-partition-table-name true > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("select add_partition('csapXXX.t_year_month_day_part_m', '202309')" "delete from csapXXX.t_year_month_day_part_m_1_prt_p_202309  where ( statis_date = '20230922' ) and ( statis_month = '202309' )")

unexpected_message_array=("drop_partition" "truncate partition")

check_message  temp1.out

echo ""
echo "======================================> table partition on statis_year, migration data on statis_date, start, `date` <==================================="
echo ""


table_name=csapdws.t_year_month_day_part_y
target_table_name=csapXXX.t_year_month_day_part_y

${run_script} --config ${config_file} --job-type model --include-table ${table_name}  --create-schema-if-not-exist true --drop-before-create true --source-warehouse self_test_source --target-warehouse self_test_target

check_run_result_code $?

echo "migrate all table data on partition column statis_year"

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_year --stat-column-value 2023

check_run_result_code $?

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_year --stat-column-value 2024

check_run_result_code $?

check_total_row_count

echo "migration data on statis_date"

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("select add_partition('csapXXX.t_year_month_day_part_y', '2023')" "delete from csapXXX.t_year_month_day_part_y  where ( statis_date = '20230922' ) and ( statis_year = '2023' )")

unexpected_message_array=("drop_partition" )

check_message  temp1.out

# --behavior-option-data-migration-clean-with-trunc-partition

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("select add_partition('csapXXX.t_year_month_day_part_y', '2023')" "delete from csapXXX.t_year_month_day_part_y  where ( statis_date = '20230922' ) and ( statis_year = '2023' )")

unexpected_message_array=("drop_partition" "truncate partition")

check_message  temp1.out

# --behavior-option-use-child-partition-table-name true

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true --behavior-option-use-child-partition-table-name true

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true --behavior-option-use-child-partition-table-name true > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("select add_partition('csapXXX.t_year_month_day_part_y', '2023')" "delete from csapXXX.t_year_month_day_part_y_1_prt_p_2023  where ( statis_date = '20230922' ) and ( statis_year = '2023' )")

unexpected_message_array=("drop_partition" "truncate partition")

check_message  temp1.out


echo ""
echo "======================================> table partition on statis_date, migration data on statis_date, start, `date` <==================================="
echo ""


table_name=csapdws.t_year_month_day_part_d
target_table_name=csapXXX.t_year_month_day_part_d

${run_script} --config ${config_file} --job-type model --include-table ${table_name}  --create-schema-if-not-exist true --drop-before-create true --source-warehouse self_test_source --target-warehouse self_test_target

check_run_result_code $?

echo "migrate all table data on partition column statis_date"

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922,20230923,20231022,20241022

check_run_result_code $?

check_total_row_count

echo "migration data on statis_date"

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("select drop_partition('csapXXX.t_year_month_day_part_d', '20230922')" )

unexpected_message_array=("add_partition" "delete" )

check_message  temp1.out

# --behavior-option-data-migration-clean-with-trunc-partition

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("select add_partition('csapXXX.t_year_month_day_part_d', '20230922')" "truncate partition")

unexpected_message_array=("drop_partition" "delete" )

check_message  temp1.out

# --behavior-option-use-child-partition-table-name true

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true --behavior-option-use-child-partition-table-name true

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true --behavior-option-use-child-partition-table-name true > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("select add_partition('csapXXX.t_year_month_day_part_d', '20230922')" "truncate partition" "from csapXXX.t_year_month_day_part_d_1_prt_p_20230922")

unexpected_message_array=("drop_partition" "delete")

check_message  temp1.out



echo ""
echo "======================================> table no partition , migration data on statis_date, start, `date` <==================================="
echo ""


table_name=csapdws.t_year_month_day_nopart
target_table_name=csapXXX.t_year_month_day_nopart

${run_script} --config ${config_file} --job-type model --include-table ${table_name}  --create-schema-if-not-exist true --drop-before-create true --source-warehouse self_test_source --target-warehouse self_test_target

check_run_result_code $?

echo "migrate all table data "

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target

check_run_result_code $?

check_total_row_count

echo "migration data on statis_date"

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("delete from csapXXX.t_year_month_day_nopart  where ( statis_date = '20230922' )" )

unexpected_message_array=("drop_partition" "add_partition" "truncate partition" )

check_message  temp1.out

# --behavior-option-data-migration-clean-with-trunc-partition

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("delete from csapXXX.t_year_month_day_nopart  where ( statis_date = '20230922' )" )

unexpected_message_array=("drop_partition" "add_partition" "truncate partition" )

check_message  temp1.out

# --behavior-option-use-child-partition-table-name true

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true --behavior-option-use-child-partition-table-name true

check_run_result_code $?

check_total_row_count

${run_script} --config ${config_file} --job-type data --include-table ${table_name} --source-warehouse self_test_source --target-warehouse self_test_target --stat-column statis_date --stat-column-value 20230922 --behavior-option-data-migration-clean-with-trunc-partition true --behavior-option-use-child-partition-table-name true > temp1.out 2>&1

echo "check expect and unexpected message"

expect_message_array=("delete from csapXXX.t_year_month_day_nopart  where ( statis_date = '20230922' )" )

unexpected_message_array=("drop_partition" "add_partition" "truncate partition" "t_year_month_day_nopart_1_prt_p")

check_message  temp1.out


echo ""
echo "======================================> DONE, `date`, [PASS] <==================================="
echo ""