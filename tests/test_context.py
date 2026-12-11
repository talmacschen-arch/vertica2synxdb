"""Tests for JobContext (computed accessors, separators, schema map)."""

import pytest

from vertica2synxdb.context import JobContext
from vertica2synxdb.common import JobType


def _ctx_with_folders():
    c = JobContext()
    c.folder_root = "/root"
    c.folder_subdir = "sub"
    c.input_folder_model = "in/model"
    c.output_folder_model = "out/model"
    c.input_folder_data = "in/data"
    c.input_folder_python = "in/py"
    c.output_folder_python = "out/py"
    c.input_folder_test_data = "in/td"
    c.output_folder_test_data = "out/td"
    c.log_folder = "log"
    c.extra_leaf_sub_dir = "leaf"
    return c


def test_folder_getters():
    c = _ctx_with_folders()
    assert c.get_input_folder_model() == "/root/sub/in/model"
    assert c.get_output_folder_model() == "/root/sub/out/model"
    assert c.get_input_folder_data() == "/root/sub/in/data"
    assert c.get_input_folder_python() == "/root/sub/in/py/leaf"
    assert c.get_output_folder_python() == "/root/sub/out/py/leaf"
    assert c.get_log_folder() == "/root/sub/log"
    assert c.get_gpfdist_log_dir() == "/root/sub/log/gpfdist"
    assert c.get_job_logs_dir() == "/root/sub/log/job_logs"


def test_task_has_job():
    c = JobContext()
    c.job_type = "model,data"
    assert c.task_has_job(JobType.SCHEMA_MIGRATION_JOB) is True
    assert c.task_has_job(JobType.DATA_MIGRATION_JOB) is True
    assert c.task_has_job(JobType.DATA_COMPARISON_JOB) is False
    assert c.task_has_job(JobType.UNKNOWN_JOB) is False

    c.job_type = "python"
    assert c.task_has_job(JobType.APPLICATION_PYTHON_MIGRATION_JOB) is True
    assert c.task_has_job(JobType.SCHEMA_MIGRATION_JOB) is False


def test_orientation_validation():
    c = JobContext()
    c.orientation = "column"
    assert c.orientation == "column"
    c.orientation = "row"
    c.orientation = None  # ok
    with pytest.raises(ValueError):
        c.orientation = "diagonal"


def test_get_compression_clause():
    c = JobContext()
    c.compression_clause = "with (appendonly=true, compresstype=zstd)"

    # orientation None/row -> raw
    assert c.get_compression_clause() == c.compression_clause
    c.orientation = "row"
    assert c.get_compression_clause() == c.compression_clause

    # column + already has orientation=column -> raw
    c.orientation = "column"
    c.compression_clause = "with (appendonly=true, orientation=column)"
    assert c.get_compression_clause() == c.compression_clause

    # column + empty clause -> constructed default
    c.compression_clause = ""
    assert c.get_compression_clause() == "with (appendonly=true, orientation=column)"

    # column + has orientation=row -> replaced
    c.compression_clause = "with (appendonly=true, orientation=row)"
    assert c.get_compression_clause() == "with (appendonly=true, orientation=column)"

    # column + appendonly only -> orientation appended after appendonly
    c.compression_clause = "with (appendonly=true, compresstype=zstd)"
    assert c.get_compression_clause() == \
        "with (appendonly=true, orientation=column, compresstype=zstd)"

    # column + no appendonly -> injected after first paren
    c.compression_clause = "with (compresstype=zstd)"
    assert c.get_compression_clause() == \
        "with (appendonly=true, orientation=column, compresstype=zstd)"


def test_tablespace_clause():
    c = JobContext()
    assert c.get_tablespace_clause() == " "
    c.tablespace_name = "ts1"
    assert c.get_tablespace_clause() == " tablespace ts1 "


def test_column_value_separator():
    c = JobContext()

    c.column_value_separator = "X01"
    assert c.is_column_value_separator_use_x01() is True
    assert c.get_column_value_separator() == "X01"
    assert c.get_column_value_separator_for_write() == chr(1)

    c.column_value_separator = "X09"
    assert c.get_column_value_separator_for_write() == "\t"

    c.column_value_separator = "X7F"
    assert c.get_column_value_separator() == "X7F"

    c.column_value_separator = "X00"
    with pytest.raises(ValueError):
        c.get_column_value_separator()

    c.column_value_separator = "X20"
    with pytest.raises(ValueError):
        c.get_column_value_separator()

    c.column_value_separator = ","
    assert c.get_column_value_separator() == ","
    assert c.get_column_value_separator_for_write() == ","

    c.column_value_separator = "ab"  # len>1, not X.., not use_mc
    with pytest.raises(ValueError):
        c.get_column_value_separator()

    c.column_value_separator = "use_mc"
    c.column_value_separator_mc = "@@"
    assert c.is_column_value_separator_use_mc() is True
    assert c.get_column_value_separator() == "@@"
    assert c.get_column_value_separator_for_write() == "@@"


def test_auto_adjust_disabled_for_special_separators():
    c = JobContext()
    c.column_value_separator_auto_adjust = True
    c.column_value_separator = "X01"
    assert c.is_column_value_separator_auto_adjust() is False
    c.column_value_separator = ","
    assert c.is_column_value_separator_auto_adjust() is True


def test_external_table_create_options():
    c = JobContext()
    c.extable_create_encoding = "UTF8"

    c.column_value_separator = ","
    c.column_value_header = False
    assert c.get_external_table_create_options() == \
        "FORMAT 'text' ( DELIMITER ',' NULL AS '\\N' ) ENCODING 'UTF8' "

    c.column_value_header = True
    assert "HEADER" in c.get_external_table_create_options()

    c.column_value_separator = "X01"
    c.column_value_header = False
    assert c.get_external_table_create_options() == \
        " FORMAT 'text' ( DELIMITER E'\\X01' NULL AS '\\N' ) ENCODING 'UTF8' "

    c.column_value_separator = "use_mc"
    c.column_value_separator_mc = "@@"
    assert c.get_external_table_create_options() == \
        " FORMAT 'CUSTOM' (FORMATTER=delimiter_in, entry_delim='@@', null='') "
    # header is forced off for mc
    assert c.is_column_value_header() is False


def test_add_table_name_strips_whitespace():
    c = JobContext()
    c.add_one_create_table_name("  csapdw . t_a\t ")
    c.add_one_data_table_name("csapdw.t_b\n")
    assert c.get_all_create_table_names() == {"csapdw.t_a"}
    assert c.get_all_data_table_names() == {"csapdw.t_b"}
    c.reset_all_create_table_data_table_names()
    assert c.get_all_create_table_names() == set()


def test_verify_and_save_schema_name_map(tmp_path):
    csv = tmp_path / "cols.csv"
    csv.write_text(
        "statdate,schema,table,unit,target\n"      # heading (skipped)
        "20231010,csapdw,TB_A,unit,csap661\n"
        "20231010,csapdw,TB_B,unit,csap\n"
        "20231011,csapdw,TB_A,unit,csapXXX\n",     # conflict: TB_A -> different target
        encoding="utf-8",
    )
    c = JobContext()
    c.config_file_name = str(tmp_path / "v2h.json")
    c.schema_table_name_map_config_file = "cangku:cols.csv"
    c.schema_table_name_map_config_file_has_heading = "true"

    c.verify_and_save_schema_name_map()

    mp = c.schema_table_name_map["cangku"]
    # keys lowercased; first mapping of TB_A wins (conflict not overwritten)
    assert mp["csapdw.tb_a"] == "csap661"
    assert mp["csapdw.tb_b"] == "csap"
    assert len(mp) == 2


def test_verify_schema_map_empty_config_is_noop():
    c = JobContext()
    c.schema_table_name_map_config_file = None
    c.verify_and_save_schema_name_map()
    assert c.schema_table_name_map is None


# --------------------------------------------------------------------------- #
# compare + dest getters (M8)                                                  #
# --------------------------------------------------------------------------- #
def test_compare_and_dest_getters_read_backing_fields():
    c = JobContext()
    c.compare_type = "count,specificColumn"
    c.compare_column = "amt"
    c.compare_algorithm = "sum,avg"
    c.compare_scale = "2"
    c.compare_last_n = "3"
    c.do_total_row_count_if_count_one_column = True
    c.dest_host = "dh"
    c.dest_port = "5432"
    c.dest_db_name = "ddb"

    assert c.get_compare_type() == "count,specificColumn"
    assert c.get_compare_column() == "amt"
    assert c.get_compare_algorithm() == "sum,avg"
    assert c.get_compare_scale() == "2"
    assert c.get_compare_last_n() == "3"
    assert c.is_do_total_row_count_if_count_one_column() is True
    assert c.get_dest_host() == "dh"
    assert c.get_dest_port() == "5432"
    assert c.get_dest_db_name() == "ddb"


def test_do_total_row_count_defaults_false():
    assert JobContext().is_do_total_row_count_if_count_one_column() is False
