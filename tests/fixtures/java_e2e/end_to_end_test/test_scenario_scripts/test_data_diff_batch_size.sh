testenv_init_script/test-init-drop-create-db.sh

run_script=`dirname $0`/../../bin/run.sh
config_file=`dirname $0`/../../config/v2h-current.json

table_name=csapdws.tb_dws_ct_vona_commu_day

# 表

${run_script} --config ${config_file} --job-type model --create-schema-if-not-exist true  --drop-before-create true --include-table ${table_name}  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "model migration, result [fail]"
  exit $run_result_code
fi

# 数据 不同批大小

run_result_code_overall=0

## 默认

${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data (default), result [fail]"
  exit $run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --stat-column statis_date --stat-column-value 20230920  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "compare (default), result [fail]"
  exit $run_result_code
fi

## 整除

### 10,1000

${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --stat-column statis_date --stat-column-value 20230920 --read-rowcount 10  --load-batchcount 1000  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data (10,1000), result [fail]"
  run_result_code_overall=$run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --stat-column statis_date --stat-column-value 20230920 --read-rowcount 10  --load-batchcount 1000  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "compare (10,1000), result [fail]"
  run_result_code_overall=$run_result_code
fi

### 10,3

${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --stat-column statis_date --stat-column-value 20230920 --read-rowcount 10  --load-batchcount 3  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data (10,3), result [fail]"
  run_result_code_overall=$run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --stat-column statis_date --stat-column-value 20230920 --read-rowcount 10  --load-batchcount 3  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "compare (10,3), result [fail]"
  run_result_code_overall=$run_result_code
fi

## 不能乘除

### 30,1000

${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --stat-column statis_date --stat-column-value 20230920 --read-rowcount 30  --load-batchcount 1000  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data (30,1000), result [fail]"
  run_result_code_overall=$run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --stat-column statis_date --stat-column-value 20230920 --read-rowcount 30  --load-batchcount 1000  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "compare (30,1000), result [fail]"
  run_result_code_overall=$run_result_code
fi

### 30,2

${run_script} --config ${config_file} --job-type data --include-table ${table_name}  --stat-column statis_date --stat-column-value 20230920 --read-rowcount 30  --load-batchcount 2  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "data (30,2), result [fail]"
  run_result_code_overall=$run_result_code
fi

${run_script} --config ${config_file} --job-type compare --include-table ${table_name}  --stat-column statis_date --stat-column-value 20230920 --read-rowcount 30  --load-batchcount 2  --source-warehouse self_test_source --target-warehouse self_test_target

run_result_code=$?

if [ $run_result_code != 0 ];
then
  echo "compare (30,2), result [fail]"
  run_result_code_overall=$run_result_code
fi

if [ $run_result_code_overall != 0 ];
then
  echo "data migration, overall result [fail]"
else
  echo "data migration, overall result [pass]"
fi

exit $run_result_code_overall


<< COMMENT_END

table rows	read-rowcount	load-batchcount	
     100	100k	            10	                p
能整除	     10	                1000	             p
	        10	                3	                p
不能整除	 30	                1000	             p
	        30	                2	                p

COMMENT_END


