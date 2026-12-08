"""Tests for cli.py (CmdLineArgs port): config load, warehouse map, CLI override."""

import json

import pytest

from vertica2synxdb import cli
from vertica2synxdb.context import JobContext
from vertica2synxdb.utility import security_utility


def _write_configs(tmp_path, main_overrides=None, target_overrides=None, general_overrides=None):
    general = {
        "compression-clause": "with (appendonly=true, compresstype=zstd)",
        "drop-before-create": "false",
        "partition-rule": {"all-table": {}},
        "datatype-map": [],
        "sql-function": [],
    }
    general.update(general_overrides or {})
    (tmp_path / "v2h-general.json").write_text(json.dumps(general), encoding="utf-8")

    target = {
        "dest-host": "10.0.0.2", "dest-port": "5432", "dest-db": "hd",
        "dest-user": "gpadmin", "dest-pwd": "pw2",
        "tablespace-name": "ts", "schema-name": "csap661",
        "folder-subdir": "sub_t", "do-add-collateC": "false",
    }
    target.update(target_overrides or {})

    main = {
        "general-config-file": "v2h-general.json",
        "job-type": "model", "mode": "offline",
        "source-warehouse": "wh_s", "target-warehouse": "wh_t",
        "folder-root": "/tmp/root", "folder-subdir": "sub0",
        "source-warehouse-map": {
            "wh_s": {"source-host": "10.0.0.1", "source-port": "5433",
                     "source-user": "dbadmin", "source-pwd": "pw", "source-db": "VMart"}
        },
        "target-warehouse-map": {"wh_t": target},
        "metadb": {"metadb-url": "jdbc:x"},
    }
    main.update(main_overrides or {})
    p = tmp_path / "v2h-main.json"
    p.write_text(json.dumps(main), encoding="utf-8")
    return str(p)


_BASE_ARGS = ["--job-type", "model", "--mode", "offline",
              "--source-warehouse", "wh_s", "--target-warehouse", "wh_t"]


def test_config_defaults_and_warehouse_map(tmp_path):
    main = _write_configs(tmp_path)
    ctx = JobContext()
    cli.process(["--config", main] + _BASE_ARGS, ctx)

    # source connection from source-warehouse-map
    assert ctx.source_host == "10.0.0.1"
    assert ctx.source_port == "5433"
    assert ctx.source_user == "dbadmin"
    assert ctx.source_pwd == "pw"
    assert ctx.source_db_name == "VMart"

    # dest connection from target-warehouse-map
    assert ctx.dest_host == "10.0.0.2"
    assert ctx.dest_db_name == "hd"
    assert ctx.tablespace_name == "ts"
    assert ctx.schema_map_to_account == "csap661"
    assert ctx.folder_subdir == "sub_t"   # target map overrides config's "sub0"
    assert ctx.do_add_collate_c is False

    # general config merged in (overrides main on clash)
    assert ctx.compression_clause == "with (appendonly=true, compresstype=zstd)"
    assert ctx.partition_rule == {"all-table": {}}

    # defaults from read_config_file
    assert ctx.fetch_size == 100000
    assert ctx.read_row_count == 100000
    assert ctx.load_batch_count == 10
    assert ctx.data_parallel_min == 4
    assert ctx.data_parallel_max == 16
    assert ctx.drop_before_create == "false"
    assert ctx.compare_type == "count,lastNStrNumColumn"
    assert ctx.compare_algorithm == "count,sum"
    assert ctx.compare_scale == "9"
    assert ctx.compare_last_n == "3"
    assert ctx.column_value_separator == "x01"
    assert ctx.column_value_separator_mc == "|@|"
    assert ctx.extable_create_encoding == "UTF8"
    assert ctx.job_type == "model"
    assert ctx.mode == "offline"
    assert ctx.extra_leaf_sub_dir == ""


def test_cli_overrides_config(tmp_path):
    main = _write_configs(tmp_path)
    ctx = JobContext()
    cli.process(["--config", main] + _BASE_ARGS +
                ["--fetch-size", "50", "--drop-before-create", "rename",
                 "--compression-clause", "custom", "--data-parallel-max", "32"], ctx)
    assert ctx.fetch_size == 50
    assert ctx.drop_before_create == "rename"
    assert ctx.compression_clause == "custom"
    assert ctx.data_parallel_max == 32


def test_no_stat_column_and_row_limit(tmp_path):
    main = _write_configs(tmp_path)
    ctx = JobContext()
    cli.process(["--config", main] + _BASE_ARGS +
                ["--stat-column", "statis_date", "--no-stat-column",
                 "--no-stat-row-limit"], ctx)
    assert ctx.stat_column == ""       # no-stat-column wins over stat-column
    assert ctx.stat_row_limit == ""


def test_password_decryption(tmp_path):
    enc_src = security_utility.do_encrypt("secret_src")
    enc_dst = security_utility.do_encrypt("secret_dst")
    main = _write_configs(
        tmp_path,
        main_overrides={"password-encrypted": True,
                        "source-warehouse-map": {"wh_s": {
                            "source-host": "h", "source-port": "1", "source-user": "u",
                            "source-pwd": enc_src, "source-db": "d"}}},
        target_overrides={"dest-pwd": enc_dst},
    )
    ctx = JobContext()
    cli.process(["--config", main] + _BASE_ARGS, ctx)
    assert ctx.password_encrypted is True
    assert ctx.source_pwd == "secret_src"
    assert ctx.dest_pwd == "secret_dst"


def test_query_mode_skips_warehouse(tmp_path):
    main = _write_configs(tmp_path)
    ctx = JobContext()
    cli.process(["--config", main, "--job-type", "query", "--mode", "offline",
                 "--query-result-file", "/tmp/result.txt"], ctx)
    assert ctx.job_type == "query"
    assert ctx.query_result_file == "/tmp/result.txt"


def test_query_requires_result_file(tmp_path):
    main = _write_configs(tmp_path)
    ctx = JobContext()
    with pytest.raises(ValueError):
        cli.process(["--config", main, "--job-type", "query", "--mode", "offline"], ctx)


def test_invalid_mode_raises(tmp_path):
    main = _write_configs(tmp_path)
    ctx = JobContext()
    with pytest.raises(ValueError):
        cli.process(["--config", main] + ["--job-type", "model", "--mode", "sideways",
                     "--source-warehouse", "wh_s", "--target-warehouse", "wh_t"], ctx)


def test_invalid_job_type_raises(tmp_path):
    main = _write_configs(tmp_path)
    ctx = JobContext()
    with pytest.raises(ValueError):
        cli.process(["--config", main] + ["--job-type", "bogus", "--mode", "offline",
                     "--source-warehouse", "wh_s", "--target-warehouse", "wh_t"], ctx)


def test_invalid_drop_before_create_raises(tmp_path):
    main = _write_configs(tmp_path)
    ctx = JobContext()
    with pytest.raises(ValueError):
        cli.process(["--config", main] + _BASE_ARGS + ["--drop-before-create", "maybe"], ctx)


def test_missing_source_warehouse_raises(tmp_path):
    main = _write_configs(tmp_path)
    ctx = JobContext()
    with pytest.raises(ValueError):
        cli.process(["--config", main, "--job-type", "model", "--mode", "offline",
                     "--target-warehouse", "wh_t"], ctx)


def test_unknown_option_errors(tmp_path):
    main = _write_configs(tmp_path)
    ctx = JobContext()
    with pytest.raises(SystemExit):
        cli.process(["--config", main, "--no-such-option", "x"], ctx)


def test_include_table_file(tmp_path):
    (tmp_path / "tables.txt").write_text("schema.t1\nschema.t2\n", encoding="utf-8")
    main = _write_configs(tmp_path, main_overrides={"include-table-file": "tables.txt"})
    ctx = JobContext()
    cli.process(["--config", main] + _BASE_ARGS, ctx)
    assert ctx.include_table == "schema.t1,schema.t2"
