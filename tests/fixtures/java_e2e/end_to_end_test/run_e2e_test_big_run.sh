# # previous end to end test (big data set)

start_time_overall=`date`

echo ""
echo "-- start at `date` --"
echo ""
echo "rm -rf test_run_result;  mkdir test_run_result; "
echo ""
rm -rf test_run_result; mkdir test_run_result;

#test_summary_file=./test_run_result/test_summary_file.txt

rm ./test_summary_file.txt
test_summary_file=./test_summary_file.txt

run_result_code_overall=0

for one_test_script in `ls test_scenario_scripts/*.sh`;
do
  echo "" | tee -a ${test_summary_file}

  start_time=`date`
  echo "== test script [${one_test_script}], start_time [${start_time}] ==" | tee -a ${test_summary_file}

  if [ ${one_test_script} != "test_scenario_scripts/test_data_migration_way_big_dataset.sh" ]
  then
      echo "== test script [${one_test_script}], test result [NOT_RUN], start_time [${start_time}], end_time [${end_time}] ==" | tee -a ${test_summary_file}

      echo "" | tee -a ${test_summary_file}

      continue
  fi

  # sh ${one_test_script} | tee ${one_test_script}.out
  # don't tee here, as the $? would be tee output, which is 0
  sh ${one_test_script}

  run_result_code=$?

  end_time=`date`
  echo "== test script [${one_test_script}], end_time [${end_time}] ==" | tee -a ${test_summary_file}

  if [ $run_result_code == 0 ]; then
    result_message="PASS"
  else
    result_message="FAIL"
    run_result_code_overall=1
  fi

  echo "== test script [${one_test_script}], test result [${result_message}], start_time [${start_time}], end_time [${end_time}] ==" | tee -a ${test_summary_file}

  echo "" | tee -a ${test_summary_file}
done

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