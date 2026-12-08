"""Command-line + config parsing, ported from com.hashdata.vt2hd.CmdLineArgs.

Populates a :class:`JobContext` from, in increasing precedence:
  1. the JSON config file (``--config``) and the general config it references
     (``general-config-file``; its keys *override* the main config's on clash,
     matching the Java merge order),
  2. the matched source/target warehouse entry,
  3. explicit command-line options.

Faithful quirks preserved from the Java original:
- ``read_config_file`` swallows its own exceptions (Java caught and
  printStackTrace'd), leaving a partially-populated context rather than raising.
- ``tablespace-name`` and ``schema-map-to-account`` are *read* on the command
  line but were never registered as options, so on the CLI they are always
  absent (they can still arrive via config / warehouse map).

Differences from Java (deliberate):
- CLI parsing uses argparse instead of commons-cli.
- The model/data/... folder *creation* is left to the entrypoint/orchestration
  layer (M10); this module only fills the context.
"""

import argparse
import json
import sys
from typing import List, Optional

from .context import JobContext
from .utility import file_utility, log_utility, string_utility
from .utility import java_regex, security_utility, check_utility

# --------------------------------------------------------------------------- #
# option registry                                                             #
# --------------------------------------------------------------------------- #
# Valued options (commons-cli .hasArg()); every one takes a string argument.
_VALUED_OPTIONS: List[str] = [
    "config", "job-type", "job-subtype", "mode",
    "include-table", "include-table-file", "target-table",
    "table-distribution-column", "table-partition-column",
    "include-python", "python-lib-filepath", "create-link-to-python-lib-filepath",
    "manual-python-dir", "schema-table-name-map-config-file",
    "schema-table-name-map-config-file-has-heading",
    "compression-clause", "orientation", "source-warehouse", "target-warehouse",
    "tablespace-name-optional", "do-add-collateC", "do-schema-map-in-script",
    "stat-column", "stat-column-value", "stat-row-limit", "try-get-data-anyway",
    "data-split-column", "data-split-column-expression-file",
    "data-parallel-min", "data-parallel-max", "data-where-extra-expression-file",
    "column-value-separator", "column-value-separator-mc",
    "column-value-separator-auto-adjust",
    "column-value-separator-auto-adjust-sample-row-limit",
    "external-table-create-options", "column-value-header",
    "fetch-size", "read-rowcount", "load-batchcount", "check-rowcount-after-insert",
    "create-schema-if-not-exist", "drop-before-create", "clean-partition-before-load",
    "truncate-before-load", "delete-before-load", "do-datadir-cleanup",
    "load-with-copy-from", "use-separate-gpfdist", "separate-gpfdist-datadir",
    "separate-gpfdist-host", "separate-gpfdist-port",
    "separate-gpfdist-external-table-path",
    "compare-type", "compare-column", "compare-algorithm", "compare-scale",
    "compare-lastN", "compare-do-total-row-count-if-count-a-column",
    "source-host", "source-port", "source-user", "source-pwd", "source-db",
    "source-options", "dest-host", "dest-port", "dest-user", "dest-pwd", "dest-db",
    "dest-options", "dest-properties",
    "folder-root", "folder-subdir", "input-folder-model", "output-folder-model",
    "input-folder-data", "input-folder-python", "output-folder-python",
    "log-folder", "input-folder-testdata", "output-folder-testdata",
    "print-log-to-console", "use-metadb", "extable-create-encoding",
    "do-replace-0x00", "replace-0x00-to", "do-replace-0x01", "replace-0x01-to",
    "debug", "debug-tablename", "gpfdist-extra-options", "data-migration-way",
    "hdfs-cluster-name", "hdfs-host", "hdfs-port", "hdfs-folder-root",
    "hdfs-folder-root-cluster-name", "hdfs-tabledata-clean-action",
    "hdfs-tabledata-clean-user", "workaround-list", "do-encrypt-input",
    "password-encrypted", "query-job-operator", "query-job-type",
    "query-include-object", "query-job-date", "query-joblog-id", "job-id-file",
    "query-result-file", "upload-from-file", "download-to-file", "extra-leaf-subdir",
    "perf-debug", "regex-test",
    "behavior-option-table-create-ignore-specify-partition-column",
    "behavior-option-data-migration-clean-with-trunc-partition",
    "behavior-option-use-child-partition-table-name",
    "behavior-option-python-conversion-change-drop-partition",
    "testdata-rowcount",
]
# Flag options (no argument).
_FLAG_OPTIONS: List[str] = ["no-stat-row-limit", "no-stat-column", "help"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    for name in _VALUED_OPTIONS:
        parser.add_argument("--" + name, dest=name.replace("-", "_"), default=None)
    for name in _FLAG_OPTIONS:
        parser.add_argument("--" + name, dest=name.replace("-", "_"), action="store_true")
    return parser


def print_usage(parser: argparse.ArgumentParser) -> None:
    sys.stdout.write("Usage: \n")
    for name in _VALUED_OPTIONS + _FLAG_OPTIONS:
        sys.stdout.write("    --%s \n" % name)


def _opt(ns, long_name: str) -> Optional[str]:
    """Value of a command-line option, or None if absent/not registered."""
    return getattr(ns, long_name.replace("-", "_"), None)


# --------------------------------------------------------------------------- #
# fastjson-equivalent accessors over a dict                                   #
# --------------------------------------------------------------------------- #
def _get_string(node: dict, key: str) -> Optional[str]:
    v = node.get(key)
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return v
    return str(v)


def _parse_boolean(s: Optional[str]) -> bool:
    """Java Boolean.parseBoolean / valueOf: True only for "true" (case-insensitive)."""
    return isinstance(s, str) and s.strip().lower() == "true"


def _get_bool_value(node: dict, key: str, default: bool) -> bool:
    """fastjson getBooleanValue(key, default)."""
    v = node.get(key)
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1")
    return default


def _get_int_value(node: dict, key: str, default: int) -> int:
    v = node.get(key)
    if v is None:
        return default
    if isinstance(v, bool):
        return int(v)
    return int(v)


def _get_json(node: dict, key: str):
    """fastjson getJSONObject/getJSONArray: the nested value or None."""
    return node.get(key)


def _read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _resolve_under(parent_path: str, name: str) -> str:
    """Absolute ``name`` as-is, otherwise joined under ``parent_path``."""
    return name if name.strip().startswith("/") else parent_path + name


# --------------------------------------------------------------------------- #
# config file                                                                 #
# --------------------------------------------------------------------------- #
def read_config_file(file_name: Optional[str], ctx: JobContext) -> None:
    if file_name is None:
        return
    try:
        content = _read_text(file_name)
        ctx.config_file_content = content
        ctx.config_file_name = file_name

        root = json.loads(content)

        ctx.debug = _get_bool_value(root, "debug", False)
        ctx.debug_table_name = _get_bool_value(root, "debug-tablename", False)

        pos = file_name.rfind("/")
        parent_path = file_name[: pos + 1]

        # merge general config (its keys override the main config's)
        general = _get_string(root, "general-config-file")
        gpath = _resolve_under(parent_path, general)
        groot = json.loads(_read_text(gpath))
        for k, v in groot.items():
            root[k] = v

        cdf = _get_string(root, "column-datatype-file")
        if string_utility.is_not_empty_string(cdf):
            ctx.column_datatype_map = file_utility.read_column_data_type_file(
                _resolve_under(parent_path, cdf))
        else:
            ctx.column_datatype_map = None

        ctx.job_type = _get_string(root, "job-type")
        ctx.job_sub_type = _get_string(root, "job-subtype")
        ctx.mode = _get_string(root, "mode")

        ctx.include_table = _get_string(root, "include-table")
        include_table_file = _get_string(root, "include-table-file")
        if string_utility.is_not_empty_string(include_table_file):
            fc = file_utility.read_file_and_flatten(_resolve_under(parent_path, include_table_file))
            if not fc:
                raise ValueError("include-table-file [%s] does not have valid content." % include_table_file)
            ctx.include_table = ",".join(fc)

        ctx.target_table = _get_string(root, "target-table")
        ctx.table_distribution_column = _get_string(root, "table-distribution-column")
        ctx.table_partition_column = _get_string(root, "table-partition-column")
        ctx.include_python = _get_string(root, "include-python")

        ctx.python_lib_file_path = _get_string(root, "python-lib-filepath")
        clink = _get_string(root, "create-link-to-python-lib-filepath")
        ctx.create_link_to_python_lib_file_path = "true" if string_utility.is_empty_string(clink) else clink

        ctx.manual_python_dir = _get_string(root, "manual-python-dir")
        ctx.schema_table_name_map_config_file = _get_string(root, "schema-table-name-map-config-file")
        heading = _get_string(root, "schema-table-name-map-config-file-has-heading")
        ctx.schema_table_name_map_config_file_has_heading = heading if string_utility.is_not_empty_string(heading) else "true"

        ctx.compression_clause = _get_string(root, "compression-clause")
        ctx.orientation = _get_string(root, "orientation")

        ctx.do_add_collate_c = _get_bool_value(root, "do-add-collateC", True)
        ctx.behavior_option_table_create_ignore_specify_part_col = _get_bool_value(
            root, "behavior-option-table-create-ignore-specify-partition-column", False)
        ctx.behavior_option_data_migration_clean_with_trunc_part = _get_bool_value(
            root, "behavior-option-data-migration-clean-with-trunc-partition", False)
        ctx.behavior_option_use_child_part_table_name = _get_bool_value(
            root, "behavior-option-use-child-partition-table-name", False)
        ctx.behavior_option_python_conversion_change_drop_partition = _get_bool_value(
            root, "behavior-option-python-conversion-change-drop-partition", False)

        ctx.source_warehouse = _get_string(root, "source-warehouse")
        ctx.target_warehouse = _get_string(root, "target-warehouse")
        ctx.tablespace_name = _get_string(root, "tablespace-name")
        tno = _get_string(root, "tablespace-name-optional")
        ctx.tablespace_name_optional = tno if string_utility.is_not_empty_string(tno) else "false"

        ctx.stat_column = _get_string(root, "stat-column")
        ctx.stat_column_value = _get_string(root, "stat-column-value")
        ctx.stat_row_limit = _get_string(root, "stat-row-limit")
        ctx.try_get_data_anyway = _get_string(root, "try-get-data-anyway")

        enc = _get_string(root, "extable-create-encoding")
        ctx.extable_create_encoding = enc if string_utility.is_not_empty_string(enc) else "UTF8"

        ctx.do_replace_0x00 = _get_bool_value(root, "do-replace-0x00", False)
        r00 = _get_string(root, "replace-0x00-to")
        ctx.replace_0x00to = r00 if string_utility.is_not_empty_string(r00) else " "
        ctx.do_replace_0x01 = _get_bool_value(root, "do-replace-0x01", False)
        r01 = _get_string(root, "replace-0x01-to")
        ctx.replace_0x01to = r01 if string_utility.is_not_empty_string(r01) else " "

        cvs = _get_string(root, "column-value-separator")
        ctx.column_value_separator = cvs if string_utility.is_not_empty_string(cvs) else "x01"
        cvsmc = _get_string(root, "column-value-separator-mc")
        ctx.column_value_separator_mc = cvsmc if string_utility.is_not_empty_string(cvsmc) else "|@|"
        ctx.column_value_separator_auto_adjust = _get_bool_value(root, "column-value-separator-auto-adjust", True)
        ctx.column_value_separator_auto_adjust_sample_row_limit = _get_int_value(
            root, "column-value-separator-auto-adjust-sample-row-limit", 3)
        ctx.column_value_header = _get_bool_value(root, "column-value-header", True)

        dsc = _get_string(root, "data-split-column")
        if string_utility.is_not_empty_string(dsc):
            ctx.data_split_column_expr_list = [x.strip() for x in dsc.split(",")]
        dscf = _get_string(root, "data-split-column-expression-file")
        if string_utility.is_not_empty_string(dscf):
            fc = file_utility.read_file_and_flatten(_resolve_under(parent_path, dscf))
            if not fc:
                raise ValueError("data-split-column-expression-file [%s] does not have valid content." % dscf)
            ctx.data_split_column_expr_list = fc

        ctx.external_table_create_options = _get_string(root, "external-table-create-options")

        ctx.fetch_size = _get_int_value(root, "fetch-size", 100 * 1000)
        ctx.read_row_count = _get_int_value(root, "read-rowcount", 100 * 1000)
        ctx.load_batch_count = _get_int_value(root, "load-batchcount", 10)
        ctx.data_parallel_min = _get_int_value(root, "data-parallel-min", 4)
        ctx.data_parallel_max = _get_int_value(root, "data-parallel-max", 16)
        ctx.check_rowcount_after_insert = _get_bool_value(root, "check-rowcount-after-insert", False)

        ctx.create_schema_if_not_exist = _get_bool_value(root, "create-schema-if-not-exist", True)
        dbc = _get_string(root, "drop-before-create")
        ctx.drop_before_create = dbc if string_utility.is_not_empty_string(dbc) else "false"
        ctx.clean_partition_before_load = _get_bool_value(root, "clean-partition-before-load", True)
        ctx.truncate_before_load = _get_bool_value(root, "truncate-before-load", False)
        ctx.delete_before_load = _get_bool_value(root, "delete-before-load", True)
        ctx.do_datadir_cleanup = _get_bool_value(root, "do-datadir-cleanup", True)
        ctx.load_with_copy_from = _get_bool_value(root, "load-with-copy-from", False)

        ctx.use_separate_gpfdist = _get_bool_value(root, "use-separate-gpfdist", False)
        ctx.separate_gpfdist_data_dir = _get_string(root, "separate-gpfdist-datadir")
        ctx.separate_gpfdist_host = _get_string(root, "separate-gpfdist-host")
        sgp = _get_string(root, "separate-gpfdist-port")
        if sgp is not None:
            ctx.separate_gpfdist_port = int(sgp)
        ctx.separate_gpfdist_ext_table_path = _get_string(root, "separate-gpfdist-external-table-path")

        ct = _get_string(root, "compare-type")
        ctx.compare_type = "count,lastNStrNumColumn" if ct is None else ct
        ctx.compare_column = _get_string(root, "compare-column")
        ca = _get_string(root, "compare-algorithm")
        ctx.compare_algorithm = "count,sum" if ca is None else ca
        cs = _get_string(root, "compare-scale")
        ctx.compare_scale = "9" if cs is None else cs
        cln = _get_string(root, "compare-lastN")
        ctx.compare_last_n = "3" if cln is None else cln
        ctx.do_total_row_count_if_count_one_column = _get_bool_value(
            root, "compare-do-total-row-count-if-count-a-column", True)

        ctx.source_host = _get_string(root, "source-host")
        ctx.source_port = _get_string(root, "source-port")
        ctx.source_user = _get_string(root, "source-user")
        ctx.source_pwd = _get_string(root, "source-pwd")
        ctx.source_db_name = _get_string(root, "source-db")
        ctx.source_options = _get_string(root, "source-options")

        ctx.dest_host = _get_string(root, "dest-host")
        ctx.dest_port = _get_string(root, "dest-port")
        ctx.dest_user = _get_string(root, "dest-user")
        ctx.dest_pwd = _get_string(root, "dest-pwd")
        ctx.dest_db_name = _get_string(root, "dest-db")
        ctx.dest_options = _get_string(root, "dest-options")
        ctx.dest_db_properties = _get_json(root, "dest-properties")

        fr = _get_string(root, "folder-root")
        ctx.folder_root = fr if string_utility.is_not_empty_string(fr) else "./"
        ctx.folder_subdir = _get_string(root, "folder-subdir")
        ctx.input_folder_model = _get_string(root, "input-folder-model")
        ctx.output_folder_model = _get_string(root, "output-folder-model")
        ctx.input_folder_data = _get_string(root, "input-folder-data")
        ctx.input_folder_python = _get_string(root, "input-folder-python")
        ctx.output_folder_python = _get_string(root, "output-folder-python")
        ctx.input_folder_test_data = _get_string(root, "input-folder-testdata")
        ctx.output_folder_test_data = _get_string(root, "output-folder-testdata")

        ctx.gpfdist_extra_options = _get_string(root, "gpfdist-extra-options")

        ctx.data_migration_way = "select-together"
        dmw = _get_string(root, "data-migration-way")
        if string_utility.is_not_empty_string(dmw):
            ctx.data_migration_way = dmw

        ctx.print_log_to_console = _get_bool_value(root, "print-log-to-console", False)
        ctx.use_meta_db = _get_bool_value(root, "use-metadb", True)

        ctx.hdfs_cluster_name = _get_string(root, "hdfs-cluster-name")
        ctx.hdfs_host = _get_string(root, "hdfs-host")
        ctx.hdfs_port = _get_string(root, "hdfs-port")
        ctx.hdfs_folder_root = _get_string(root, "hdfs-folder-root")
        ctx.hdfs_folder_root_cluster_name = _get_string(root, "hdfs-folder-root-cluster-name")
        ctx.hdfs_tabledata_clean_action = _get_string(root, "hdfs-tabledata-clean-action")
        ctx.hdfs_tabledata_clean_user = _get_string(root, "hdfs-tabledata-clean-user")

        ctx.password_encrypted = _get_bool_value(root, "password-encrypted", False)

        ctx.metadb = _get_json(root, "metadb")
        ctx.source_warehouse_map = _get_json(root, "source-warehouse-map")
        ctx.target_warehouse_map = _get_json(root, "target-warehouse-map")
        ctx.datatype = _get_json(root, "datatype-map")
        ctx.datatype_v2 = _get_json(root, "datatype-map-v2")
        ctx.schema_map = _get_json(root, "schema-map")
        ctx.sql_functions = _get_json(root, "sql-function")
        ctx.python_elements = _get_json(root, "python-element")
        ctx.partition_rule = _get_json(root, "partition-rule")

        lf = _get_string(root, "log-folder")
        ctx.log_folder = lf if string_utility.is_not_empty_string(lf) else "./log"

        ctx.testdata_row_count = _get_int_value(root, "testdata-rowcount", 100)
        ctx.workaround_list = _get_string(root, "workaround-list")

    except Exception:  # faithful to Java: swallow + log, leave ctx partial
        log_utility.print_run_info_f("read_config_file failed for [%s]", file_name)
        import traceback
        traceback.print_exc()


# --------------------------------------------------------------------------- #
# full CLI processing                                                         #
# --------------------------------------------------------------------------- #
def process(args: List[str], ctx: JobContext) -> None:
    parser = build_parser()
    try:
        ns = parser.parse_args(args)

        if _opt(ns, "help"):
            print_usage(parser)
            sys.exit(0)

        do_encrypt_input = _opt(ns, "do-encrypt-input")
        if string_utility.is_not_empty_string(do_encrypt_input):
            enc = security_utility.do_encrypt(do_encrypt_input.strip())
            sys.stdout.write("doEncrypt, [%s] --> [%s]\n" % (do_encrypt_input, enc))
            dec = security_utility.do_decrypt(enc)
            sys.stdout.write("doDecrypt, [%s] --> [%s]\n" % (enc, dec))
            sys.exit(0)

        regex_test = _opt(ns, "regex-test")
        if string_utility.is_not_empty_string(regex_test):
            nodes = json.loads(_read_text(regex_test))
            for one in nodes:
                ri, rf, rt = one.get("input"), one.get("from"), one.get("to")
                sys.stdout.write('input: "%s"\n\n' % ri)
                sys.stdout.write('replaceAll: "%s" ==> "%s"\n\n' % (rf, rt))
                sys.stdout.write('result: "%s"\n\n' % java_regex.replace_all(ri, rf, rt))
            sys.exit(0)

        # read config file
        read_config_file(_opt(ns, "config"), ctx)

        # job type (config value or CLI) — required (used by warehouse checks)
        job_type = ctx.job_type
        if _opt(ns, "job-type") is not None:
            job_type = _opt(ns, "job-type")
        if job_type is None:
            raise ValueError("jobType is null.")

        is_query = job_type.lower() == "query"

        source_warehouse = _opt(ns, "source-warehouse")
        if not is_query:
            if string_utility.is_not_empty_string(source_warehouse):
                ctx.source_warehouse = source_warehouse
            else:
                raise ValueError("invalid source-warehouse: " + str(source_warehouse))

        target_warehouse = _opt(ns, "target-warehouse")
        if not is_query:
            if string_utility.is_not_empty_string(target_warehouse):
                ctx.target_warehouse = target_warehouse
            else:
                raise ValueError("invalid target-warehouse: " + str(target_warehouse))

        # source warehouse map lookup
        source_warehouse_map = ctx.source_warehouse_map
        if source_warehouse_map is None:
            raise ValueError("invalid sourceWarehouseMap: None")
        source_info = source_warehouse_map.get(source_warehouse) if source_warehouse else None
        if not is_query:
            if source_info is None:
                raise ValueError("config file does not have sourceWarehouse: " + str(source_warehouse))
            for key, attr in (
                ("source-host", "source_host"), ("source-port", "source_port"),
                ("source-user", "source_user"), ("source-pwd", "source_pwd"),
                ("source-db", "source_db_name"), ("data-migration-way", "data_migration_way"),
                ("hdfs-cluster-name", "hdfs_cluster_name"), ("hdfs-host", "hdfs_host"),
                ("hdfs-port", "hdfs_port"), ("hdfs-folder-root", "hdfs_folder_root"),
                ("hdfs-folder-root-cluster-name", "hdfs_folder_root_cluster_name"),
                ("hdfs-tabledata-clean-action", "hdfs_tabledata_clean_action"),
                ("hdfs-tabledata-clean-user", "hdfs_tabledata_clean_user"),
            ):
                val = _get_string(source_info, key)
                if string_utility.is_not_empty_string(val):
                    setattr(ctx, attr, val)

        # target warehouse map lookup
        target_warehouse_map = ctx.target_warehouse_map
        if target_warehouse_map is None:
            raise ValueError("invalid targetWarehouseMap: None")
        target_info = target_warehouse_map.get(target_warehouse) if target_warehouse else None
        if not is_query:
            if target_info is None:
                raise ValueError("config file does not have targetWarehouse: " + str(target_warehouse))
            for key, attr in (
                ("dest-host", "dest_host"), ("dest-port", "dest_port"),
                ("dest-db", "dest_db_name"), ("dest-user", "dest_user"),
                ("dest-pwd", "dest_pwd"), ("dest-options", "dest_options"),
                ("DSN-name", "dest_dsn_name"), ("tablespace-name", "tablespace_name"),
                ("schema-name", "schema_map_to_account"),
                ("do-schema-map-in-script", "do_schema_map_of_script"),
                ("folder-subdir", "folder_subdir"),
                ("compression-clause", "compression_clause"),
                ("dest-warehouse", "dest_warehouse"),
            ):
                val = _get_string(target_info, key)
                if string_utility.is_not_empty_string(val):
                    setattr(ctx, attr, val)
            collate = _get_string(target_info, "do-add-collateC")
            if string_utility.is_not_empty_string(collate):
                ctx.do_add_collate_c = _parse_boolean(collate)

        # ----- override with command line options -----
        config_file_name = ctx.config_file_name
        pos = config_file_name.rfind("/")
        parent_path = config_file_name[: pos + 1]

        if _opt(ns, "job-type") is not None:
            ctx.job_type = _opt(ns, "job-type")
        if ctx.job_type is None:
            raise ValueError("jobType is null.")
        for sub in ctx.job_type.strip().split(","):
            if sub.lower() not in ("model", "python", "data", "compare", "testdata", "query", "transfer"):
                raise ValueError("invalid jobType: " + sub + ".")

        _set_if(ns, ctx, "job-subtype", "job_sub_type", non_empty=True)

        mode = _opt(ns, "mode")
        if mode is not None:
            ctx.mode = mode
        if ctx.mode is None:
            raise ValueError("mode is null.")
        if ctx.mode.lower() not in ("online", "offline"):
            raise ValueError("invalid mode: " + ctx.mode + ".")

        if _opt(ns, "include-table") is not None:
            ctx.include_table = _opt(ns, "include-table")
        include_table_file = _opt(ns, "include-table-file")
        if string_utility.is_not_empty_string(include_table_file):
            fc = file_utility.read_file_and_flatten(_resolve_under(parent_path, include_table_file))
            if not fc:
                raise ValueError("include-table-file [%s] does not have valid content." % include_table_file)
            ctx.include_table = ",".join(fc)

        if _opt(ns, "target-table") is not None:
            ctx.target_table = _opt(ns, "target-table")
        if string_utility.is_not_empty_string(ctx.target_table):
            if "." in ctx.target_table:
                raise ValueError("target-table [%s] does not support contain schema name." % ctx.target_table)
            if string_utility.is_not_empty_string(ctx.include_table) and "," in ctx.include_table:
                raise ValueError("target-table [%s] does not support multiple names in include-table [%s]."
                                 % (ctx.target_table, ctx.include_table))

        for opt_name, attr in (("table-distribution-column", "table_distribution_column"),
                               ("table-partition-column", "table_partition_column"),
                               ("include-python", "include_python")):
            v = _opt(ns, opt_name)
            if string_utility.is_not_empty_string(v):
                setattr(ctx, attr, v)

        python_lib = _opt(ns, "python-lib-filepath")
        if string_utility.is_not_empty_string(python_lib):
            ctx.python_lib_file_path = python_lib
        clink = _opt(ns, "create-link-to-python-lib-filepath")
        if string_utility.is_not_empty_string(clink):
            ctx.create_link_to_python_lib_file_path = clink
        if string_utility.is_not_empty_string(clink) and clink.lower() == "true":
            if string_utility.is_empty_string(python_lib):
                raise ValueError("Invalid setting, createLinkToPythonLibFilePath [%s], pythonLibFilePath [%s]\n"
                                 % (clink, python_lib))

        _set_if(ns, ctx, "manual-python-dir", "manual_python_dir", non_empty=True)
        _set_if(ns, ctx, "schema-table-name-map-config-file", "schema_table_name_map_config_file", non_empty=True)
        _set_if(ns, ctx, "schema-table-name-map-config-file-has-heading",
                     "schema_table_name_map_config_file_has_heading")
        _set_if(ns, ctx, "compression-clause", "compression_clause")

        orientation = _opt(ns, "orientation")
        if orientation is not None:
            ctx.orientation = orientation  # validating property

        tablespace_name = _opt(ns, "tablespace-name")  # not a registered option -> None
        if tablespace_name is not None:
            ctx.tablespace_name = tablespace_name
        _set_if(ns, ctx, "tablespace-name-optional", "tablespace_name_optional")

        if "model" in ctx.job_type.lower() or "python" in ctx.job_type.lower():
            if string_utility.is_not_empty_string(ctx.tablespace_name_optional):
                if not _parse_boolean(ctx.tablespace_name_optional):
                    if string_utility.is_empty_string(ctx.tablespace_name):
                        raise ValueError("Config invalid, tablespace-name-optional [%s], tablespace-name [%s]"
                                         % (ctx.tablespace_name_optional, ctx.tablespace_name))

        sma = _opt(ns, "schema-map-to-account")  # not a registered option -> None
        if sma is not None:
            ctx.schema_map_to_account = sma
        _set_if(ns, ctx, "do-schema-map-in-script", "do_schema_map_of_script")

        _set_bool_if(ns, ctx, "do-add-collateC", "do_add_collate_c")
        _set_bool_if(ns, ctx, "behavior-option-table-create-ignore-specify-partition-column",
                          "behavior_option_table_create_ignore_specify_part_col")
        _set_bool_if(ns, ctx, "behavior-option-data-migration-clean-with-trunc-partition",
                          "behavior_option_data_migration_clean_with_trunc_part")
        _set_bool_if(ns, ctx, "behavior-option-use-child-partition-table-name",
                          "behavior_option_use_child_part_table_name")
        _set_bool_if(ns, ctx, "behavior-option-python-conversion-change-drop-partition",
                          "behavior_option_python_conversion_change_drop_partition")

        _set_if(ns, ctx, "data-migration-way", "data_migration_way", non_empty=True)
        _set_bool_if(ns, ctx, "print-log-to-console", "print_log_to_console", non_empty=True)
        _set_bool_if(ns, ctx, "use-metadb", "use_meta_db", non_empty=True)

        for opt_name, attr in (("hdfs-cluster-name", "hdfs_cluster_name"), ("hdfs-host", "hdfs_host"),
                               ("hdfs-port", "hdfs_port"), ("hdfs-folder-root", "hdfs_folder_root"),
                               ("hdfs-folder-root-cluster-name", "hdfs_folder_root_cluster_name"),
                               ("hdfs-tabledata-clean-action", "hdfs_tabledata_clean_action"),
                               ("hdfs-tabledata-clean-user", "hdfs_tabledata_clean_user")):
            v = _opt(ns, opt_name)
            if string_utility.is_not_empty_string(v):
                setattr(ctx, attr, v)

        # data
        if _opt(ns, "no-stat-column"):
            ctx.stat_column = ""
        elif _opt(ns, "stat-column") is not None:
            ctx.stat_column = _opt(ns, "stat-column")

        _set_if(ns, ctx, "stat-column-value", "stat_column_value")

        if _opt(ns, "no-stat-row-limit"):
            ctx.stat_row_limit = ""
        elif _opt(ns, "stat-row-limit") is not None:
            ctx.stat_row_limit = _opt(ns, "stat-row-limit")

        _set_if(ns, ctx, "try-get-data-anyway", "try_get_data_anyway", non_empty=True)
        _set_if(ns, ctx, "extable-create-encoding", "extable_create_encoding")
        _set_bool_if(ns, ctx, "do-replace-0x00", "do_replace_0x00")
        _set_if(ns, ctx, "replace-0x00-to", "replace_0x00to")
        _set_bool_if(ns, ctx, "do-replace-0x01", "do_replace_0x01")
        _set_if(ns, ctx, "replace-0x01-to", "replace_0x01to")

        _set_if(ns, ctx, "column-value-separator", "column_value_separator")
        _set_bool_if(ns, ctx, "column-value-separator-auto-adjust", "column_value_separator_auto_adjust")
        cvsasrl = _opt(ns, "column-value-separator-auto-adjust-sample-row-limit")
        if cvsasrl is not None:
            ctx.column_value_separator_auto_adjust_sample_row_limit = int(cvsasrl)
        _set_bool_if(ns, ctx, "column-value-header", "column_value_header")

        etco = _opt(ns, "external-table-create-options")
        if string_utility.is_not_empty_string(etco):
            ctx.external_table_create_options = etco

        dsc = _opt(ns, "data-split-column")
        if string_utility.is_not_empty_string(dsc):
            ctx.data_split_column_expr_list = [x.strip() for x in dsc.split(",")]
        dscf = _opt(ns, "data-split-column-expression-file")
        if string_utility.is_not_empty_string(dscf):
            fc = file_utility.read_file_and_flatten(_resolve_under(parent_path, dscf))
            if not fc:
                raise ValueError("data-split-column-expression-file [%s] does not have valid content." % dscf)
            ctx.data_split_column_expr_list = fc
        dwef = _opt(ns, "data-where-extra-expression-file")
        if string_utility.is_not_empty_string(dwef):
            fc = file_utility.read_file_and_flatten(_resolve_under(parent_path, dwef))
            if not fc:
                raise ValueError("data-where-extra-expression-file [%s] does not have valid content." % dwef)
            ctx.data_where_extra_expr_list = fc

        fs = _opt(ns, "fetch-size")
        if string_utility.is_not_empty_string(fs):
            ctx.fetch_size = int(fs)
        rrc = _opt(ns, "read-rowcount")
        if rrc is not None:
            ctx.read_row_count = int(rrc)
        lbc = _opt(ns, "load-batchcount")
        if lbc is not None:
            ctx.load_batch_count = int(lbc)
        dpmin = _opt(ns, "data-parallel-min")
        if string_utility.is_not_empty_string(dpmin):
            ctx.data_parallel_min = int(dpmin)
        dpmax = _opt(ns, "data-parallel-max")
        if string_utility.is_not_empty_string(dpmax):
            ctx.data_parallel_max = int(dpmax)
        _set_bool_if(ns, ctx, "check-rowcount-after-insert", "check_rowcount_after_insert", non_empty=True)

        # action
        _set_bool_if(ns, ctx, "create-schema-if-not-exist", "create_schema_if_not_exist")
        _set_if(ns, ctx, "drop-before-create", "drop_before_create")
        if ctx.drop_before_create.lower() not in ("true", "false", "rename"):
            raise ValueError("drop-before-create, invalid value [%s]." % ctx.drop_before_create)
        _set_bool_if(ns, ctx, "clean-partition-before-load", "clean_partition_before_load")
        _set_bool_if(ns, ctx, "truncate-before-load", "truncate_before_load")
        _set_bool_if(ns, ctx, "delete-before-load", "delete_before_load")
        _set_bool_if(ns, ctx, "do-datadir-cleanup", "do_datadir_cleanup")
        _set_bool_if(ns, ctx, "load-with-copy-from", "load_with_copy_from")
        _set_bool_if(ns, ctx, "use-separate-gpfdist", "use_separate_gpfdist")
        _set_if(ns, ctx, "separate-gpfdist-datadir", "separate_gpfdist_data_dir")
        _set_if(ns, ctx, "separate-gpfdist-host", "separate_gpfdist_host")
        sgp = _opt(ns, "separate-gpfdist-port")
        if sgp is not None:
            ctx.separate_gpfdist_port = int(sgp)
        _set_if(ns, ctx, "separate-gpfdist-external-table-path", "separate_gpfdist_ext_table_path")

        # compare
        _set_if(ns, ctx, "compare-type", "compare_type")
        _set_if(ns, ctx, "compare-column", "compare_column")
        _set_if(ns, ctx, "compare-algorithm", "compare_algorithm")
        _set_if(ns, ctx, "compare-scale", "compare_scale")
        _set_if(ns, ctx, "compare-lastN", "compare_last_n")
        if ctx.compare_last_n is not None and not check_utility.is_numeric(ctx.compare_last_n):
            raise ValueError("Invalid parameter compare-lastN [%s]" % ctx.compare_last_n)
        _set_bool_if(ns, ctx, "compare-do-total-row-count-if-count-a-column",
                          "do_total_row_count_if_count_one_column")

        # connection
        for opt_name, attr in (("source-host", "source_host"), ("source-port", "source_port"),
                               ("source-user", "source_user"), ("source-pwd", "source_pwd"),
                               ("source-db", "source_db_name"), ("source-options", "source_options"),
                               ("dest-host", "dest_host"), ("dest-port", "dest_port"),
                               ("dest-user", "dest_user"), ("dest-pwd", "dest_pwd"),
                               ("dest-db", "dest_db_name"), ("dest-options", "dest_options")):
            v = _opt(ns, opt_name)
            if v is not None:
                setattr(ctx, attr, v)

        # input/output dir
        for opt_name, attr in (("folder-root", "folder_root"), ("folder-subdir", "folder_subdir"),
                               ("input-folder-model", "input_folder_model"),
                               ("output-folder-model", "output_folder_model"),
                               ("input-folder-data", "input_folder_data"),
                               ("input-folder-python", "input_folder_python"),
                               ("output-folder-python", "output_folder_python"),
                               ("input-folder-testdata", "input_folder_test_data"),
                               ("output-folder-testdata", "output_folder_test_data"),
                               ("log-folder", "log_folder"),
                               ("gpfdist-extra-options", "gpfdist_extra_options")):
            v = _opt(ns, opt_name)
            if v is not None:
                setattr(ctx, attr, v)

        _set_bool_if(ns, ctx, "debug", "debug")
        _set_bool_if(ns, ctx, "debug-tablename", "debug_table_name")

        _set_bool_if(ns, ctx, "password-encrypted", "password_encrypted")
        if ctx.password_encrypted:
            if ctx.source_pwd is not None:
                ctx.source_pwd = security_utility.do_decrypt(ctx.source_pwd)
            if ctx.dest_pwd is not None:
                ctx.dest_pwd = security_utility.do_decrypt(ctx.dest_pwd)

        trc = _opt(ns, "testdata-rowcount")
        if trc is not None:
            ctx.testdata_row_count = int(trc)

        _set_if(ns, ctx, "workaround-list", "workaround_list")
        _set_if(ns, ctx, "perf-debug", "perf_debug", non_empty=True)
        _set_if(ns, ctx, "query-job-operator", "query_job_operator", non_empty=True)
        _set_if(ns, ctx, "query-job-type", "query_job_type", non_empty=True)
        _set_if(ns, ctx, "query-job-date", "query_job_date", non_empty=True)
        _set_if(ns, ctx, "query-include-object", "query_include_object", non_empty=True)

        if ctx.job_type.lower() == "query":
            query_result_file = _opt(ns, "query-result-file")
            if string_utility.is_empty_string(query_result_file):
                raise ValueError("query-result-file parameter missing value.")
            ctx.query_result_file = query_result_file
            if (string_utility.is_not_empty_string(ctx.job_sub_type)
                    and ctx.job_sub_type.lower() == "query-job-log"):
                query_joblog_id = _opt(ns, "query-joblog-id")
                if string_utility.is_empty_string(query_joblog_id):
                    raise ValueError("query-joblog-id parameter missing value.")
                ctx.query_joblog_id = query_joblog_id

        _set_if(ns, ctx, "job-id-file", "job_id_file", non_empty=True)
        _set_if(ns, ctx, "upload-from-file", "upload_from_file", non_empty=True)
        _set_if(ns, ctx, "download-to-file", "download_to_file", non_empty=True)

        ctx.extra_leaf_sub_dir = ""
        els = _opt(ns, "extra-leaf-subdir")
        if string_utility.is_not_empty_string(els):
            ctx.extra_leaf_sub_dir = els

    except Exception as e:
        sys.stdout.write("\nError parsing command line arguments: %s \n" % e)
        print_usage(parser)
        raise

    # -- small helpers bound as attributes below (see module tail) --


# Small helpers to keep the long process() body compact: set ctx.attr from an
# option when present ("present" = non-empty when non_empty, else not-None).
def _set_if(ns, ctx, opt_name, attr, non_empty=False):
    v = _opt(ns, opt_name)
    ok = string_utility.is_not_empty_string(v) if non_empty else (v is not None)
    if ok:
        setattr(ctx, attr, v)


def _set_bool_if(ns, ctx, opt_name, attr, non_empty=False):
    v = _opt(ns, opt_name)
    ok = string_utility.is_not_empty_string(v) if non_empty else (v is not None)
    if ok:
        setattr(ctx, attr, _parse_boolean(v))
