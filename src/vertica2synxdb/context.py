"""Job context, ported from com.hashdata.vt2hd.JobContext.

A data holder for all program parameters (parsed from the command line and the
JSON config by CmdLineArgs, which lands in M3's second half), plus the computed
accessors the Java getters carried.

Porting conventions used here:
- Plain Java fields become plain snake_case attributes, set to their Java
  defaults in ``__init__`` (None for String, 0 for int/long, False for boolean,
  None for JSON objects, list/set for the collections).
- Java getters/setters that carried *logic* become explicit methods named
  ``get_*`` / ``set_*`` / ``is_*`` so they stay recognisable; the raw backing
  value keeps the plain attribute name (e.g. ``compression_clause`` raw +
  ``get_compression_clause()`` computed).
- ``orientation`` keeps its validating setter via a property.
- Path joins use ``/`` (Java ``File.separator`` on the Linux deploy host).

The model/data/python/testdata/gpfdist input-output folder *creation* that the
Java ``LogUtility.init`` performed is the context/orchestration layer's job
(deferred here from M2); it will be wired in when the entrypoint lands (M10).
"""

import re
from typing import Dict, List, Optional, Set

from .common.job_type import JobType
from .utility import file_utility, log_utility, string_utility

SEP = "/"

# Whitespace stripped from table-name tokens. Java used ``[ \f\t\v]+`` where
# Java's ``\v`` is the *vertical-whitespace class* (incl. \n \r), so this
# effectively removes all whitespace; ``\s+`` matches that intent.
_WS_RE = re.compile(r"\s+")


class JobContext:
    def __init__(self) -> None:
        # connections (raw json-ish)
        self.src_conn: Optional[str] = None
        self.dst_conn: Optional[str] = None

        # config
        self.config_file_name: Optional[str] = None
        self.config_file_content: Optional[str] = None

        self.job_type: Optional[str] = None
        self.job_sub_type: Optional[str] = None
        self.mode: Optional[str] = None

        self.include_table: Optional[str] = None
        self.target_table: Optional[str] = None
        self.include_python: Optional[str] = None
        self.python_lib_file_path: Optional[str] = None
        self.create_link_to_python_lib_file_path: Optional[str] = None
        self.manual_python_dir: Optional[str] = None
        self.schema_table_name_map_config_file: Optional[str] = None
        self.schema_table_name_map_config_file_has_heading: Optional[str] = None

        # built by verify_and_save_schema_name_map()
        self.schema_table_name_map: Optional[Dict[str, Dict[str, str]]] = None

        self.table_distribution_column: Optional[str] = None
        self.table_partition_column: Optional[str] = None
        self.compression_clause: Optional[str] = None  # raw; see get_compression_clause()
        self._orientation: Optional[str] = None

        self.source_warehouse: Optional[str] = None
        self.target_warehouse: Optional[str] = None
        self.tablespace_name: Optional[str] = None
        self.tablespace_name_optional: Optional[str] = None

        self.do_add_collate_c: bool = False
        self.behavior_option_table_create_ignore_specify_part_col: bool = False
        self.behavior_option_data_migration_clean_with_trunc_part: bool = False
        self.behavior_option_use_child_part_table_name: bool = False
        self.behavior_option_python_conversion_change_drop_partition: bool = False

        self.schema_map_to_account: Optional[str] = None
        self.do_schema_map_of_script: Optional[str] = None

        # data
        self.stat_column: Optional[str] = None
        self.stat_column_value: Optional[str] = None
        self.stat_row_limit: Optional[str] = None
        self.try_get_data_anyway: Optional[str] = None
        self.extable_create_encoding: Optional[str] = None
        self.do_replace_0x00: bool = False
        self.replace_0x00to: Optional[str] = None
        self.do_replace_0x01: bool = False
        self.replace_0x01to: Optional[str] = None

        self.column_value_separator: Optional[str] = None  # raw; see get_column_value_separator()
        self.column_value_separator_mc: Optional[str] = None
        self.column_value_separator_auto_adjust: bool = False  # raw; see is_*()
        self.column_value_separator_auto_adjust_sample_row_limit: int = 0

        self.external_table_create_options: Optional[str] = None  # raw; see get_*()
        self.column_value_header: bool = False  # raw; see is_column_value_header()

        self.data_split_column_expr_list: Optional[List[str]] = None
        self.data_where_extra_expr_list: Optional[List[str]] = None
        self.data_parallel_min: int = 0
        self.data_parallel_max: int = 0
        self.fetch_size: int = 0
        self.read_row_count: int = 0
        self.load_batch_count: int = 0
        self.check_rowcount_after_insert: bool = False

        # extra action
        self.create_schema_if_not_exist: bool = False
        self.drop_before_create: Optional[str] = None
        self.clean_partition_before_load: bool = False
        self.truncate_before_load: bool = False
        self.delete_before_load: bool = False
        self.do_datadir_cleanup: bool = False

        # compare
        self.compare_type: Optional[str] = None
        self.compare_column: Optional[str] = None
        self.compare_algorithm: Optional[str] = None
        self.compare_scale: Optional[str] = None
        self.compare_last_n: Optional[str] = None
        self.do_total_row_count_if_count_one_column: bool = False

        # connection info
        self.source_host: Optional[str] = None
        self.source_port: Optional[str] = None
        self.source_user: Optional[str] = None
        self.source_pwd: Optional[str] = None
        self.source_db_name: Optional[str] = None
        self.source_options: Optional[str] = None

        self.dest_host: Optional[str] = None
        self.dest_port: Optional[str] = None
        self.dest_user: Optional[str] = None
        self.dest_pwd: Optional[str] = None
        self.dest_db_name: Optional[str] = None
        self.dest_options: Optional[str] = None
        self.dest_warehouse: Optional[str] = None
        self.dest_db_properties = None  # list (was fastjson JSONArray)
        self.dest_dsn_name: Optional[str] = None
        self.v4x: bool = False

        # input/output folders (leaf names; full paths via get_* methods)
        self.folder_root: Optional[str] = None
        self.folder_subdir: Optional[str] = None
        self.input_folder_model: Optional[str] = None
        self.output_folder_model: Optional[str] = None
        self.input_folder_data: Optional[str] = None
        self.input_folder_python: Optional[str] = None
        self.output_folder_python: Optional[str] = None
        self.input_folder_test_data: Optional[str] = None
        self.output_folder_test_data: Optional[str] = None
        self.log_folder: Optional[str] = None

        self.data_migration_way: Optional[str] = None
        # select-vsql: pass vsql's -C (connection load balancing). Java hardcodes it on;
        # kept configurable because on some clusters (e.g. K8s with a redirect to an
        # unreachable backend) -C makes vsql's SSL negotiation time out. Default True
        # preserves Java behaviour.
        self.vsql_load_balance: bool = True
        # Extra stderr substrings to treat as benign when deciding whether vsql
        # "started" (Java only ever tolerated a "license" line). Default EMPTY =
        # exact Java behaviour; a caller can add e.g. "0-safe" for a single-node
        # (k=0) CE source cluster that emits a benign WARNING 6046 on every connect.
        self.vsql_benign_stderr_markers: list = []
        self.print_log_to_console: bool = False
        self.use_meta_db: bool = False

        # hdfs
        self.hdfs_cluster_name: Optional[str] = None
        self.hdfs_host: Optional[str] = None
        self.hdfs_port: Optional[str] = None
        self.hdfs_folder_root: Optional[str] = None
        self.hdfs_tabledata_clean_action: Optional[str] = None
        self.hdfs_tabledata_clean_user: Optional[str] = None
        self.hdfs_folder_root_cluster_name: Optional[str] = None
        # datalake_fdw read-in (M7c revisit): the dst reads the exported parquet via a
        # datalake_fdw foreign table. The server needs the HDFS RPC port (NOT the
        # webhdfs HTTP port that hdfs_port carries for the delete command), plus the
        # auth mode / rpc protection. compression matches what Vertica EXPORT writes
        # (default Snappy). hdfs_namenodes reuses hdfs_host.
        self.hdfs_rpc_port: str = "9000"
        self.hdfs_auth_method: str = "simple"
        self.hadoop_rpc_protection: str = "authentication"
        # 'false' for simple-auth HDFS: without it the segment's HDFS client negotiates a
        # secured data-transfer protocol the datanode rejects (hdfsOpenFile errno=5).
        self.hdfs_data_transfer_protocol: str = "false"
        self.hdfs_parquet_compression: str = "snappy"
        # HDFS identity the datalake_fdw user mapping reads as. Vertica EXPORT TO PARQUET
        # writes files mode 0660 owned by its HDFS user, so a different reader (e.g.
        # gpadmin) gets no read permission (surfaces as hdfsOpenFile errno=5). Default to
        # the source (Vertica) user, which owns the exported files; override if Vertica
        # impersonates a different HDFS user.
        self.hdfs_read_user: Optional[str] = None

        self.perf_debug: Optional[str] = None
        self.job_id: Optional[str] = None

        # query job
        self.query_job_operator: Optional[str] = None
        self.query_job_type: Optional[str] = None
        self.query_job_date: Optional[str] = None
        self.query_include_object: Optional[str] = None
        self.query_result_file: Optional[str] = None
        self.job_id_file: Optional[str] = None
        self.query_joblog_id: Optional[str] = None

        self.upload_from_file: Optional[str] = None
        self.download_to_file: Optional[str] = None
        self.extra_leaf_sub_dir: Optional[str] = None
        self.workaround_list: Optional[str] = None
        self.debug: bool = False
        self.debug_table_name: bool = False
        self.gpfdist_extra_options: Optional[str] = None
        self.help: bool = False

        self.do_encrypt_input: Optional[str] = None
        self.password_encrypted: bool = False
        self.testdata_row_count: int = 0
        self.load_with_copy_from: bool = False

        # separate gpfdist service
        self.use_separate_gpfdist: bool = False
        self.separate_gpfdist_data_dir: Optional[str] = None
        self.separate_gpfdist_host: Optional[str] = None
        self.separate_gpfdist_port: Optional[int] = None
        self.separate_gpfdist_ext_table_path: Optional[str] = None

        self.column_datatype_map: Optional[Dict[str, str]] = None

        # JSON config sections (fastjson JSONObject/JSONArray -> dict/list)
        self.metadb = None
        self.source_warehouse_map = None
        self.target_warehouse_map = None
        self.datatype = None
        self.datatype_v2 = None
        self.schema_map = None
        self.sql_functions = None
        self.python_elements = None
        self.partition_rule = None

        # accumulators
        self.all_create_table_stmts: List[str] = []
        self.all_create_table_names: Set[str] = set()
        self.all_data_table_names: Set[str] = set()

    # ------------------------------------------------------------------ #
    # orientation (validated setter)                                     #
    # ------------------------------------------------------------------ #
    @property
    def orientation(self) -> Optional[str]:
        return self._orientation

    @orientation.setter
    def orientation(self, value: Optional[str]) -> None:
        if (string_utility.is_not_empty_string(value)
                and value.lower() != "column" and value.lower() != "row"):
            raise ValueError(
                "invalid --orientation parameter value [%s], valid value: column, row. " % value
            )
        self._orientation = value

    # ------------------------------------------------------------------ #
    # compression / tablespace                                           #
    # ------------------------------------------------------------------ #
    def get_compression_clause(self) -> Optional[str]:
        cc = self.compression_clause
        if string_utility.is_empty_string(self._orientation) or self._orientation.lower() == "row":
            return cc
        if self._orientation.lower() == "column":
            if cc and "orientation=column" in cc.lower():
                return cc
            if string_utility.is_empty_string(cc):
                return "with (appendonly=true, orientation=column)"
            new = re.sub(r"(?i)orientation=row", "orientation=column", cc, count=1)
            if new == cc:
                new = re.sub(r"(?i)appendonly=true",
                             "appendonly=true, orientation=column", cc, count=1)
            if new == cc:
                new = re.sub(r"(?i)\(",
                             "(appendonly=true, orientation=column, ", cc, count=1)
            return new
        return cc

    def get_tablespace_clause(self) -> str:
        if self.tablespace_name:
            return " tablespace %s " % self.tablespace_name
        return " "

    # ------------------------------------------------------------------ #
    # column value separator                                             #
    # ------------------------------------------------------------------ #
    def is_column_value_separator_use_x01(self) -> bool:
        s = self.column_value_separator
        return len(s) == 3 and s.upper().startswith("X")

    def is_column_value_separator_use_mc(self) -> bool:
        return self.column_value_separator.lower() == "use_mc"

    def get_column_value_separator(self) -> str:
        s = self.column_value_separator
        if self.is_column_value_separator_use_x01():
            hex_value = s[1:3].upper()
            if ("01" <= hex_value <= "1F") or hex_value == "7F":
                return s
            raise ValueError("Invalid column separator value: [" + s + "]")
        if self.is_column_value_separator_use_mc():
            return self.column_value_separator_mc
        if len(s) > 1:
            raise ValueError("Invalid column separator value: [" + s + "]")
        return s

    def get_column_value_separator_for_write(self) -> str:
        s = self.column_value_separator
        if self.is_column_value_separator_use_x01():
            int_value = int(s[1:3], 16)
            return chr(int_value)
        if self.is_column_value_separator_use_mc():
            return self.column_value_separator_mc
        return s

    def is_column_value_separator_auto_adjust(self) -> bool:
        if self.is_column_value_separator_use_x01() or self.is_column_value_separator_use_mc():
            return False
        return self.column_value_separator_auto_adjust

    # ------------------------------------------------------------------ #
    # external table create options / header                             #
    # ------------------------------------------------------------------ #
    def is_column_value_header(self) -> bool:
        if self.is_column_value_separator_use_mc():
            return False
        return self.column_value_header

    def get_external_table_create_options(self) -> str:
        header_clause = "HEADER" if self.is_column_value_header() else ""
        if self.is_column_value_separator_use_x01():
            return (" FORMAT 'text' (%s DELIMITER E'\\%s' NULL AS '\\N' ) ENCODING '%s' "
                    % (header_clause, self.column_value_separator, self.extable_create_encoding))
        if self.is_column_value_separator_use_mc():
            return (" FORMAT 'CUSTOM' (FORMATTER=delimiter_in, entry_delim='%s', null='') "
                    % self.column_value_separator_mc)
        # faithful to Java: if externalTableCreateOptions is set, it returns the
        # (still-empty) local var -> an empty string.
        if string_utility.is_not_empty_string(self.external_table_create_options):
            return ""
        return ("FORMAT 'text' (%s DELIMITER '%s' NULL AS '\\N' ) ENCODING '%s' "
                % (header_clause, self.column_value_separator, self.extable_create_encoding))

    # ------------------------------------------------------------------ #
    # data-migration flags (consumed by the M7 data path)                #
    # ------------------------------------------------------------------ #
    def is_v4x(self) -> bool:
        return self.v4x

    def is_do_replace_0x00(self) -> bool:
        return self.do_replace_0x00

    def get_replace_0x00to(self) -> Optional[str]:
        return self.replace_0x00to

    def is_do_replace_0x01(self) -> bool:
        return self.do_replace_0x01

    def get_replace_0x01to(self) -> Optional[str]:
        return self.replace_0x01to

    # ---- data-migration job inputs (M7b) ----
    def get_include_table(self) -> Optional[str]:
        return self.include_table

    def get_mode(self) -> Optional[str]:
        return self.mode

    def get_stat_column(self) -> Optional[str]:
        return self.stat_column

    def get_stat_column_value(self) -> Optional[str]:
        return self.stat_column_value

    def get_stat_row_limit(self) -> Optional[str]:
        return self.stat_row_limit

    def get_data_where_extra_expr_list(self) -> Optional[List[str]]:
        return self.data_where_extra_expr_list

    def get_data_split_column_expr_list(self) -> Optional[List[str]]:
        return self.data_split_column_expr_list

    def get_read_row_count(self) -> int:
        return self.read_row_count

    def get_load_batch_count(self) -> int:
        return self.load_batch_count

    def get_data_parallel_min(self) -> int:
        return self.data_parallel_min

    def get_data_parallel_max(self) -> int:
        return self.data_parallel_max

    def get_fetch_size(self) -> int:
        return self.fetch_size

    def get_data_migration_way(self) -> Optional[str]:
        return self.data_migration_way

    def get_column_value_separator_auto_adjust_sample_row_limit(self) -> int:
        return self.column_value_separator_auto_adjust_sample_row_limit

    def set_column_value_separator(self, value: str) -> None:
        self.column_value_separator = value

    def set_column_value_header(self, value: bool) -> None:
        self.column_value_header = value

    def get_try_get_data_anyway(self) -> Optional[str]:
        return self.try_get_data_anyway

    def is_debug(self) -> bool:
        return self.debug

    def get_perf_debug(self) -> Optional[str]:
        return self.perf_debug

    def is_do_datadir_cleanup(self) -> bool:
        return self.do_datadir_cleanup

    def is_load_with_copy_from(self) -> bool:
        return self.load_with_copy_from

    def get_extable_create_encoding(self) -> Optional[str]:
        return self.extable_create_encoding

    def get_gpfdist_extra_options(self) -> Optional[str]:
        return self.gpfdist_extra_options

    def is_check_rowcount_after_insert(self) -> bool:
        return self.check_rowcount_after_insert

    def is_truncate_before_load(self) -> bool:
        return self.truncate_before_load

    def is_clean_partition_before_load(self) -> bool:
        return self.clean_partition_before_load

    def is_delete_before_load(self) -> bool:
        return self.delete_before_load

    def is_behavior_option_data_migration_clean_with_trunc_part(self) -> bool:
        return self.behavior_option_data_migration_clean_with_trunc_part

    def is_behavior_option_use_child_part_table_name(self) -> bool:
        return self.behavior_option_use_child_part_table_name

    def get_workaround_list(self) -> Optional[str]:
        return self.workaround_list

    # ---- separate-gpfdist (M7b) ----
    def is_use_separate_gpfdist(self) -> bool:
        return self.use_separate_gpfdist

    def get_separate_gpfdist_data_dir(self) -> Optional[str]:
        return self.separate_gpfdist_data_dir

    def get_separate_gpfdist_host(self) -> Optional[str]:
        return self.separate_gpfdist_host

    def get_separate_gpfdist_port(self) -> int:
        return self.separate_gpfdist_port

    def get_separate_gpfdist_ext_table_path(self) -> Optional[str]:
        return self.separate_gpfdist_ext_table_path

    # ---- source conn info used in data-migration log/flow (M7b) ----
    def get_source_host(self) -> Optional[str]:
        return self.source_host

    def get_source_port(self) -> Optional[str]:
        return self.source_port

    def get_source_db_name(self) -> Optional[str]:
        return self.source_db_name

    def get_source_user(self) -> Optional[str]:
        return self.source_user

    def get_source_pwd(self) -> Optional[str]:
        # Raw field, as connection.py reads it (decryption, if any, is applied there).
        return self.source_pwd

    def is_vsql_load_balance(self) -> bool:
        return self.vsql_load_balance

    def get_vsql_benign_stderr_markers(self) -> list:
        return self.vsql_benign_stderr_markers

    # ---- dest conn info used in data-comparison log/flow (M8) ----
    def get_dest_host(self) -> Optional[str]:
        return self.dest_host

    def get_dest_port(self) -> Optional[str]:
        return self.dest_port

    def get_dest_db_name(self) -> Optional[str]:
        return self.dest_db_name

    def get_dest_user(self) -> Optional[str]:
        return self.dest_user

    # ---- compare getters (M8) ----
    def get_compare_type(self) -> Optional[str]:
        return self.compare_type

    def get_compare_column(self) -> Optional[str]:
        return self.compare_column

    def get_compare_algorithm(self) -> Optional[str]:
        return self.compare_algorithm

    def get_compare_scale(self) -> Optional[str]:
        return self.compare_scale

    def get_compare_last_n(self) -> Optional[str]:
        return self.compare_last_n

    def is_do_total_row_count_if_count_one_column(self) -> bool:
        return self.do_total_row_count_if_count_one_column

    # ------------------------------------------------------------------ #
    # folder path getters (root/subdir + leaf)                           #
    # ------------------------------------------------------------------ #
    def _rooted(self, *parts: str) -> str:
        return SEP.join([self.folder_root, self.folder_subdir, *parts])

    def get_input_folder_model(self) -> str:
        return self._rooted(self.input_folder_model)

    def get_output_folder_model(self) -> str:
        return self._rooted(self.output_folder_model)

    def get_input_folder_data(self) -> str:
        return self._rooted(self.input_folder_data)

    def get_input_folder_python(self) -> str:
        return self._rooted(self.input_folder_python, self.extra_leaf_sub_dir)

    def get_output_folder_python(self) -> str:
        return self._rooted(self.output_folder_python, self.extra_leaf_sub_dir)

    # python-migration job parameters (fields already populated by the M3b CLI);
    # these thin getters are consumed by ApplicationPythonMigrationJob (M9b).
    def get_manual_python_dir(self) -> Optional[str]:
        return self.manual_python_dir

    def get_include_python(self) -> Optional[str]:
        return self.include_python

    def get_python_lib_file_path(self) -> Optional[str]:
        return self.python_lib_file_path

    def get_create_link_to_python_lib_file_path(self) -> Optional[str]:
        return self.create_link_to_python_lib_file_path

    def get_do_schema_map_of_script(self) -> Optional[str]:
        return self.do_schema_map_of_script

    def get_job_sub_type(self) -> Optional[str]:
        return self.job_sub_type

    def is_behavior_option_python_conversion_change_drop_partition(self) -> bool:
        return bool(self.behavior_option_python_conversion_change_drop_partition)

    def get_input_folder_test_data(self) -> str:
        return self._rooted(self.input_folder_test_data)

    def get_output_folder_test_data(self) -> str:
        return self._rooted(self.output_folder_test_data)

    def get_log_folder(self) -> str:
        return self._rooted(self.log_folder)

    def get_gpfdist_log_dir(self) -> str:
        return self.get_log_folder() + SEP + "gpfdist"

    def get_job_logs_dir(self) -> str:
        return self.get_log_folder() + SEP + "job_logs"

    def get_input_folder_data_hdfs(self) -> str:
        # Mirror Java string concatenation semantics: a null operand stringifies
        # to the literal "null" (JobContext.getInputFolderDataHdfs). On a NON-HDFS
        # run hdfs_folder_root is None, and Java eagerly builds a harmless
        # "null/<subdir>/<data>" path here that is only ever consumed by the HDFS
        # migration way — so this getter must not raise (Python's None + str does).
        def _j(v):
            return "null" if v is None else v
        p = _j(self.hdfs_folder_root) + SEP + _j(self.folder_subdir) + SEP + _j(self.input_folder_data)
        normalized = file_utility.get_hdfs_path_normalized(p)
        log_utility.print_run_info_f(
            "getInputFolderDataHdfs(), inputFolderDataHdfs [%s], return inputFolderDataHdfsNormalized [%s] \n",
            p, normalized,
        )
        return normalized

    # ------------------------------------------------------------------ #
    # HDFS getters (M7c hdfs export-to-parquet path)                      #
    # ------------------------------------------------------------------ #
    def get_hdfs_cluster_name(self):
        return self.hdfs_cluster_name

    def get_hdfs_host(self):
        return self.hdfs_host

    def get_hdfs_port(self):
        return self.hdfs_port

    def get_hdfs_folder_root_cluster_name(self):
        return self.hdfs_folder_root_cluster_name

    def get_hdfs_tabledata_clean_action(self):
        return self.hdfs_tabledata_clean_action

    def get_hdfs_tabledata_clean_user(self):
        return self.hdfs_tabledata_clean_user

    # datalake_fdw server options (M7c revisit) ----
    def get_hdfs_rpc_port(self):
        return self.hdfs_rpc_port

    def get_hdfs_auth_method(self):
        return self.hdfs_auth_method

    def get_hadoop_rpc_protection(self):
        return self.hadoop_rpc_protection

    def get_hdfs_data_transfer_protocol(self):
        return self.hdfs_data_transfer_protocol

    def get_hdfs_read_user(self):
        """HDFS identity datalake_fdw reads exported files as (owner of the 0660 parquet).

        Defaults to the source (Vertica) user, which owns the exported files.
        """
        return self.hdfs_read_user or self.get_source_user() or self.dest_user

    def get_hdfs_parquet_compression(self):
        return self.hdfs_parquet_compression

    # ------------------------------------------------------------------ #
    # schema.table name map (CSV config)                                 #
    # ------------------------------------------------------------------ #
    def verify_and_save_schema_name_map(self) -> None:
        if string_utility.is_empty_string(self.schema_table_name_map_config_file):
            return

        self.schema_table_name_map = {}
        conflict: Dict[str, Set[str]] = {}

        root_config = self.config_file_name
        pos = root_config.rfind(SEP)
        parent_path = root_config[: pos + 1]

        config_files = self.schema_table_name_map_config_file.strip().split(",")
        for one in config_files:
            parts = one.strip().split(":")
            source_warehouse = parts[0]
            one_config_file = parts[1]

            self.schema_table_name_map.setdefault(source_warehouse, {})
            conflict.setdefault(source_warehouse, set())

            if one_config_file.strip().startswith(SEP):
                config_file_path = one_config_file
            else:
                config_file_path = parent_path + one_config_file
            log_utility.print_run_info_f(
                "processing, source warehouse [%s], file [%s]. \n", source_warehouse, config_file_path)

            file_content = file_utility.read_file_and_flatten(config_file_path)
            if not file_content:
                raise ValueError("file [%s] does not have valid content." % one_config_file)

            start = 1 if (self.schema_table_name_map_config_file_has_heading or "").lower() == "true" else 0
            for i in range(start, len(file_content)):
                line = file_content[i].strip()
                if line == "":
                    continue
                cols = line.split(",")
                if len(cols) < 5:
                    raise ValueError(
                        "Invalid line, not 5 items, line [%d], content [%s]. " % (i + 1, line))
                schema = cols[1]
                table = cols[2]
                target_schema = cols[4]
                if schema.strip() == "" or table.strip() == "" or target_schema.strip() == "":
                    raise ValueError(
                        "Invalid line, schema/table/targetSchema one is empty, line [%d], content [%s]. "
                        % (i + 1, line))

                schema_table_name = "%s.%s" % (schema, table)
                key = schema_table_name.lower()
                existing = self.schema_table_name_map[source_warehouse].get(key)
                if existing is not None:
                    if existing.lower() != target_schema.lower():
                        log_utility.print_run_info_f(
                            "schema.table mapping rule conflict, file [%s], line [%d], "
                            "content [%s --> %s],  conflict with existing rule [%s --> %s]. \n",
                            config_file_path, i + 1, schema_table_name, target_schema,
                            schema_table_name, existing)
                        conflict[source_warehouse].add(schema_table_name)
                else:
                    self.schema_table_name_map[source_warehouse][key] = target_schema

            log_utility.print_run_info_f(
                "source warehouse [%s], file [%s], total schema.table mapping rule set (total: %d). \n",
                source_warehouse, config_file_path, len(self.schema_table_name_map[source_warehouse]))
            log_utility.print_run_info_f(
                "source warehouse [%s], file [%s], total schema.table mapping rule conflict set "
                "(total: %d). Detail: %s \n",
                source_warehouse, config_file_path, len(conflict[source_warehouse]),
                conflict[source_warehouse])

    # ------------------------------------------------------------------ #
    # accumulators                                                       #
    # ------------------------------------------------------------------ #
    def add_one_create_table_stmt(self, stmt: str) -> None:
        self.all_create_table_stmts.append(stmt)

    def get_all_create_table_stmts(self) -> List[str]:
        return self.all_create_table_stmts

    def reset_all_create_table_stmts(self) -> None:
        self.all_create_table_stmts = []

    def add_one_create_table_name(self, table_name: str) -> None:
        self.all_create_table_names.add(_WS_RE.sub("", table_name))

    def get_all_create_table_names(self) -> Set[str]:
        return self.all_create_table_names

    def add_one_data_table_name(self, table_name: str) -> None:
        self.all_data_table_names.add(_WS_RE.sub("", table_name))

    def get_all_data_table_names(self) -> Set[str]:
        return self.all_data_table_names

    def reset_all_create_table_data_table_names(self) -> None:
        self.all_create_table_names = set()
        self.all_data_table_names = set()

    # ------------------------------------------------------------------ #
    # job dispatch                                                       #
    # ------------------------------------------------------------------ #
    def task_has_job(self, job: JobType) -> bool:
        job_type_array = [j for j in self.job_type.split(",")]
        keyword = {
            JobType.APPLICATION_PYTHON_MIGRATION_JOB: "python",
            JobType.SCHEMA_MIGRATION_JOB: "model",
            JobType.DATA_MIGRATION_JOB: "data",
            JobType.DATA_COMPARISON_JOB: "compare",
            JobType.TESTDATA_JOB: "testdata",
            JobType.QUERY_JOB: "query",
            JobType.TRANSFER_JOB: "transfer",
        }.get(job)
        if keyword is None:
            return False
        return any(j.lower() == keyword for j in job_type_array)

    def __str__(self) -> str:
        return "JobContext: xxx"
