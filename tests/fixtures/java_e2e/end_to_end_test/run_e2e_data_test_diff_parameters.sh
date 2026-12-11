# it would take around 1 hour.

PROGRAM_BIN_PLACE=`dirname $0`
CONFIG_FILE_TEMPLATE=${PROGRAM_BIN_PLACE}/config_file_for_test/v2h-1.0.0.template.json
CONFIG_FILE_RUN=${PROGRAM_BIN_PLACE}/../config/v2h-current.json

generate_config_file()
{
    case_id=$1
    data_migration_way=$2
    load_with_copy_from=$3
    extable_create_encoding=$4
    do_replace_0x00=$5
    do_replace_0x01=$6
    use_separate_gpfdist=$7

    echo "== case_id [${case_id}], generate config file ==" | tee -a ${test_summary_file}

    CONFIG_FILE_GENERATED=${CONFIG_FILE_TEMPLATE}.${case_id}.generated
    rm ${CONFIG_FILE_GENERATED}

    sed "s/<placeholder_data-migration-way>/${data_migration_way}/g" ${CONFIG_FILE_TEMPLATE} | sed "s/<placeholder_load-with-copy-from>/${load_with_copy_from}/g" | sed "s/<placeholder_use-separate-gpfdist>/${use_separate_gpfdist}/g" | sed "s/<placeholder_extable-create-encoding>/${extable_create_encoding}/g" | sed "s/<placeholder_do-replace-0x00>/${do_replace_0x00}/g" | sed "s/<placeholder_do-replace-0x01>/${do_replace_0x01}/g" > ${CONFIG_FILE_GENERATED}

    if [ $# -eq 9 ]; then
        separate_gpfdist_host=$8
        separate_gpfdist_port=$9

        sed "s/<placeholder_separate-gpfdist-host>/${separate_gpfdist_host}/g" ${CONFIG_FILE_GENERATED} | sed "s/<placeholder_separate-gpfdist-port>/${separate_gpfdist_port}/g" > ${CONFIG_FILE_GENERATED}.temp

        mv ${CONFIG_FILE_GENERATED}.temp ${CONFIG_FILE_GENERATED}

    fi

    ln -s -f ../end_to_end_test/config_file_for_test/v2h-1.0.0.template.json.${case_id}.generated ${CONFIG_FILE_RUN}

    ls -lrt ${CONFIG_FILE_GENERATED} ${CONFIG_FILE_RUN}
    head -n 3 ${CONFIG_FILE_GENERATED}; wc ${CONFIG_FILE_GENERATED};
    head -n 3 ${CONFIG_FILE_RUN};       wc ${CONFIG_FILE_RUN};
}

run_test()
{
    case_id=$1

    # we only run applicable test,
    # some is not applicable to test diff, e.g. dirty data test (string data containing 0x01) , would fail by default (using 0x01 as separator), user need to try other separator manually with luck (luckily there's a separator that is not in the string dirty data)
    for one_test_script in `cat data_test_diff_parameters.list.txt`;
    do
      echo "" | tee -a ${test_summary_file}

      start_time=`date`
      echo "== case_id [${case_id}], test script [${one_test_script}], start_time [${start_time}] ==" | tee -a ${test_summary_file}

      # sh ${one_test_script} | tee ${one_test_script}.out
      # don't tee here, as the $? would be tee output, which is 0
      sh ${one_test_script}

      run_result_code=$?

      end_time=`date`
      echo "== case_id [${case_id}], test script [${one_test_script}], end_time [${end_time}] ==" | tee -a ${test_summary_file}

      if [ $run_result_code == 0 ]; then
        result_message="PASS"
      else
        result_message="FAIL"
        run_result_code_overall=1
      fi

      echo "== case_id [${case_id}], test script [${one_test_script}], test result [${result_message}], start_time [${start_time}], end_time [${end_time}] ==" | tee -a ${test_summary_file}

      echo "" | tee -a ${test_summary_file}
    done
}

HDFS_HOST=192.168.192.233
HDFS_HTTP_PORT=50070

clean_hdfs_testdata()
{
    echo ""
    echo "curl -i -X DELETE 'http://${HDFS_HOST}:${HDFS_HTTP_PORT}/webhdfs/v1/tmp/hashdata?op=DELETE&recursive=true&user.name=dbadmin' "
    echo ""
    curl -i -X DELETE "http://${HDFS_HOST}:${HDFS_HTTP_PORT}/webhdfs/v1/tmp/hashdata?op=DELETE&recursive=true&user.name=dbadmin"
}

start_time_overall=`date`

echo ""
echo "-- start at start_time_overall """
echo ""

export DROP_CREATE_DB=1
testenv_init_script/test-init-drop-create-db.sh
unset DROP_CREATE_DB

test_summary_file=./test_summary_file.txt
rm ${test_summary_file}

run_result_code_overall=0

###################################################################################################################################################


# case 1: 1st edition way

case_id=case-1-select_together-gpfdist

data_migration_way=select-together
load_with_copy_from=false
extable_create_encoding=UTF8
do_replace_0x00=false
do_replace_0x01=false
use_separate_gpfdist=false
separate_gpfdist_host=1.2.3.4
separate_gpfdist_port=0001

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} ${do_replace_0x00} ${do_replace_0x01} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id

# case 1.1: 1st edition way, with LATIN1 as encoding

case_id=case-1_1-select_together-gpfdist-LATIN1

data_migration_way=select-together
load_with_copy_from=false
extable_create_encoding=LATIN1
do_replace_0x00=false
do_replace_0x01=false
use_separate_gpfdist=false
separate_gpfdist_host=1.2.3.4
separate_gpfdist_port=0001

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} ${do_replace_0x00} ${do_replace_0x01} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id

# case 1.2: 1st edition way, with replace 0x00 and 0x01

case_id=case-1_2-select_together-gpfdist-replace-0x00-0x01

data_migration_way=select-together
load_with_copy_from=false
extable_create_encoding=UTF8
do_replace_0x00=true
do_replace_0x01=true
use_separate_gpfdist=false
separate_gpfdist_host=1.2.3.4
separate_gpfdist_port=0001

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} ${do_replace_0x00} ${do_replace_0x01} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id

# put his earlier as we use it for in real world.
# case 4: introduce select-vsql way

case_id=case-4-select_vsql-gpfdist

data_migration_way=select-vsql
load_with_copy_from=false
extable_create_encoding=UTF8
do_replace_0x00=false
do_replace_0x01=false
use_separate_gpfdist=false
separate_gpfdist_host=1.2.3.4
separate_gpfdist_port=0001

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} ${do_replace_0x00} ${do_replace_0x01} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id

# case 4.1: introduce select-vsql way

case_id=case-4_1-select_vsql-gpfdist

data_migration_way=select-vsql
load_with_copy_from=false
extable_create_encoding=UTF8
do_replace_0x00=true
do_replace_0x01=true
use_separate_gpfdist=false
separate_gpfdist_host=1.2.3.4
separate_gpfdist_port=0001

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} ${do_replace_0x00} ${do_replace_0x01} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id

# case 2: introduce select-fetch way

case_id=case-2-select_fetch-gpfdist

data_migration_way=select-fetch
load_with_copy_from=false
extable_create_encoding=UTF8
do_replace_0x00=false
do_replace_0x01=false
use_separate_gpfdist=false
separate_gpfdist_host=1.2.3.4
separate_gpfdist_port=0001

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} ${do_replace_0x00} ${do_replace_0x01} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id

# case 3: introduce hdfs way

case_id=case-3-hdfs

data_migration_way=hdfs
load_with_copy_from=false
extable_create_encoding=UTF8
do_replace_0x00=false
do_replace_0x01=false
use_separate_gpfdist=false
separate_gpfdist_host=1.2.3.4
separate_gpfdist_port=0001

clean_hdfs_testdata

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} ${do_replace_0x00} ${do_replace_0x01} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id


# case 5: introduce load with copy way

# 5.1 with normal select

case_id=case-5_1-select_together-copy

data_migration_way=select-together
load_with_copy_from=true
extable_create_encoding=UTF8
do_replace_0x00=false
do_replace_0x01=false
use_separate_gpfdist=false
separate_gpfdist_host=1.2.3.4
separate_gpfdist_port=0001

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} ${do_replace_0x00} ${do_replace_0x01} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id

# 5.2 with vsql select

case_id=case-5_2-select_vsql-copy

data_migration_way=select-vsql
load_with_copy_from=true
extable_create_encoding=UTF8
do_replace_0x00=false
do_replace_0x01=false
use_separate_gpfdist=false
separate_gpfdist_host=1.2.3.4
separate_gpfdist_port=0001

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} ${do_replace_0x00} ${do_replace_0x01} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id

# case 6: introduce use separate gpfdist way

# start gpfdist

# with respect to v2h-1.0.0.template.json,   "separate-gpfdist-datadir": "/home/gpadmin/gpfdist_data_dir_1/vertica2hashdata_gpfdist",
rm -rf /home/gpadmin/gpfdist_data_dir_1/
mkdir -p /home/gpadmin/gpfdist_data_dir_1/vertica2hashdata_gpfdist

../lib/gphome/bin/gpfdist -d /home/gpadmin/gpfdist_data_dir_1/ -p 8081 -l /home/gpadmin/gpfdist_data_dir_1/gpfdist.log  -m 268435456 &


# 6.1 normal select (using direct gpfdist service ip/port)

case_id=case-6_1-select_together-separate_gpfdist

data_migration_way=select-together
load_with_copy_from=false
extable_create_encoding=UTF8
do_replace_0x00=false
do_replace_0x01=false
use_separate_gpfdist=true
separate_gpfdist_host=192.168.192.233
separate_gpfdist_port=8081

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} ${do_replace_0x00} ${do_replace_0x01} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id

# 6.2 vsql select (using direct gpfdist service ip/port)

case_id=case-6_2-select_vsql-separate_gpfdist

data_migration_way=select-vsql
load_with_copy_from=false
extable_create_encoding=UTF8
do_replace_0x00=false
do_replace_0x01=false
use_separate_gpfdist=true
separate_gpfdist_host=192.168.192.233
separate_gpfdist_port=8081

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} ${do_replace_0x00} ${do_replace_0x01} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id

<<COMMENT

nginx machine has been deleted. need to re-create it or install it on this machine

# 6.3 quick select (using nginx fwd gpfdist service ip/port)

case_id=case-6_3-select_vsql-separate_gpfdist_nginx

data_migration_way=select-vsql
load_with_copy_from=false
extable_create_encoding=UTF8
use_separate_gpfdist=true
separate_gpfdist_host=192.168.192.233
separate_gpfdist_port=80

generate_config_file $case_id $data_migration_way  $load_with_copy_from ${extable_create_encoding} $use_separate_gpfdist $separate_gpfdist_host $separate_gpfdist_port

run_test $case_id

COMMENT

# stop gpfdist

ps -ef | grep gpfdist | grep 8081 | grep -v grep
gpfdist_process_id=`ps -ef | grep gpfdist | grep 8081 | grep -v grep | awk '{print $2}'`
echo "kill -9 ${gpfdist_process_id}"
kill -9 ${gpfdist_process_id}

echo "" | tee -a ${test_summary_file}

###################################################################################################################################################

# total result print

end_time_overall=`date`

if [ $run_result_code_overall == 0 ]; then
    result_message="PASS"
  else
    result_message="FAIL"
fi

echo "== Overall test result [${result_message}], start_time [${start_time_overall}], end_time [${end_time_overall}] ==" | tee -a ${test_summary_file}

echo "" | tee -a ${test_summary_file}

echo ""
echo "----------------------------------------------"
echo ""

cat ${test_summary_file}

echo ""
echo "----------------------------------------------"
echo ""

echo ""
echo "# restore config file"
echo ""

pushd `dirname $0`/../config
ln -s -f v2h-1.0.0.json v2h-current.json
popd
