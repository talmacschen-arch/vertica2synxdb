

test_pipeline_model_data_compare.sh

test_pipeline_model_data_compare_2.sh    -- use 'select-vsql', anything else is same as test_pipeline_model_data_compare.

test_pipeline_model_data_compare_new.sh  -- same as test_pipeline_model_data_compare.sh. it's in data_test_diff_parameters.list.txt. 
so todo: 
- maybe we could remove test_pipeline_model_data_compare.sh  since it's same
- also we may remove test_pipeline_model_data_compare_2.sh , since data_test_diff_parameters.list.txt does cover 'select-vsql'

test_pipeline_model_data_compare_diff_target_table_name.sh -- diff target table name, in data_test_diff_parameters.list.txt also