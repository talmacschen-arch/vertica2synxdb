
./run_e2e_test.sh > run_e2e_test.sh.out 2>&1

./run_e2e_data_test_diff_parameters.sh > run_e2e_data_test_diff_parameters.sh.out 2>&1 


<<COMMENT

# tail run_e2e_test.sh.out
== Overall test result [PASS], start_time [Fri Sep  6 14:42:21 CST 2024], end_time [Fri Sep  6 14:55:35 CST 2024] ==

# tail  run_e2e_data_test_diff_parameters.sh.out
== Overall test result [PASS], start_time [Fri Sep  6 14:55:35 CST 2024], end_time [Fri Sep  6 15:47:54 CST 2024] ==

COMMENT