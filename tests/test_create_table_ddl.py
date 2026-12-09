"""Tests for CreateTableDDL (M6a core), the Vertica -> SynxDB table rewriter.

Inputs are two-part (namespace-stripped) CREATE TABLE statements as they look
after do_native_conversion's V25 pre-pass. segmented_by is set directly to
simulate the round-2 projection -> distribution-key injection.

Business intent verified: distribution key from the projection lands as
DISTRIBUTED BY; inline PK/UNIQUE (+DISABLED) is removed so the target accepts the
DDL; config-driven PARTITION BY LIST is generated; REPLICATED/RANDOMLY/v4x and
drop-before-create behave as specified; datatype mapping is wired in.
"""

import pytest

from vertica2synxdb.context import JobContext
from vertica2synxdb.sqlprocess.ddl import CreateTableDDL

REP_SALES = """CREATE TABLE v2s_m6.rep_sales
(
    id int NOT NULL,
    statis_month varchar(6) NOT NULL,
    amount numeric(18,4)
)
PARTITION BY (rep_sales.statis_month);"""

REP_SALES_NOPART = """CREATE TABLE v2s_m6.rep_sales
(
    id int NOT NULL,
    statis_month varchar(6) NOT NULL,
    amount numeric(18,4)
);"""

REP_PK = """CREATE TABLE v2s_m6.rep_pk
(
    k int NOT NULL,
    v varchar(20),
    CONSTRAINT C_PRIMARY PRIMARY KEY (k) DISABLED
);"""


def _ctx():
    return JobContext()


def test_parse_name_and_partition():
    d = CreateTableDDL(_ctx())
    d.parse(REP_SALES)
    assert d.schema_table_name == "v2s_m6.rep_sales"
    # remove_schema_name(rep_sales.statis_month) -> statis_month
    assert d.partition_by == "statis_month"


def test_parse_missing_name_raises():
    d = CreateTableDDL(_ctx())
    with pytest.raises(ValueError):
        d.parse("SELECT 1 FROM t")


def test_distribution_by_injected_before_partition():
    d = CreateTableDDL(_ctx())
    d.parse(REP_SALES)
    d.segmented_by = "id,statis_month"  # injected by round-2
    out = d.convert()
    # no partition-rule -> source PARTITION BY kept; DISTRIBUTED BY inserted before it
    assert "DISTRIBUTED BY (id,statis_month)\nPARTITION BY" in out
    assert out.endswith(";\n")


def test_no_segmented_means_no_distribution_clause():
    d = CreateTableDDL(_ctx())
    d.parse(REP_SALES)  # segmented_by stays None
    out = d.convert()
    assert "DISTRIBUTED" not in out


def test_inline_primary_key_disabled_is_dropped():
    d = CreateTableDDL(_ctx())
    d.parse(REP_PK)
    d.segmented_by = "k"
    out = d.convert()
    assert "DISABLED" not in out
    assert "PRIMARY KEY" not in out
    assert "CONSTRAINT" not in out
    assert "DISTRIBUTED BY (k)" in out
    # the real columns survive
    assert "k int NOT NULL" in out
    assert "v varchar(20)" in out


def test_partition_rule_list_enum_generated():
    ctx = _ctx()
    ctx.partition_rule = {
        "v2s_m6.rep_sales": {
            "partition-type": "list",
            "partition-column-name": "statis_month",
            "partition-column-type": "string",
            "partition-column-value": "202601,202602",
        }
    }
    d = CreateTableDDL(ctx)
    d.parse(REP_SALES)
    d.segmented_by = "id"
    out = d.convert()
    assert "PARTITION BY LIST (statis_month)" in out
    assert "PARTITION p_202601 VALUES ('202601')" in out
    assert "PARTITION p_202602 VALUES ('202602')" in out
    # trailing comma of the last partition is trimmed
    assert "VALUES ('202602'),\n)" not in out
    assert "DISTRIBUTED BY (id)\nPARTITION BY LIST" in out


def test_distributed_replicated_removes_partition():
    d = CreateTableDDL(_ctx())
    d.parse(REP_SALES)
    d.segmented_by = "DISTRIBUTED_REPLICATED"
    out = d.convert()
    assert "DISTRIBUTED REPLICATED" in out
    assert "PARTITION BY" not in out


def test_distributed_randomly():
    d = CreateTableDDL(_ctx())
    d.parse(REP_SALES_NOPART)
    d.segmented_by = "DISTRIBUTED_RANDOMLY"
    out = d.convert()
    assert "DISTRIBUTED RANDOMLY" in out


def test_v4x_forces_randomly_over_distributed_by():
    ctx = _ctx()
    ctx.v4x = True
    d = CreateTableDDL(ctx)
    d.parse(REP_SALES_NOPART)
    d.segmented_by = "id,statis_month"
    out = d.convert()
    assert "DISTRIBUTED RANDOMLY" in out
    assert "DISTRIBUTED BY" not in out


def test_drop_before_create_true_prepends_drop():
    ctx = _ctx()
    ctx.drop_before_create = "true"
    d = CreateTableDDL(ctx)
    d.parse(REP_SALES_NOPART)
    d.segmented_by = "id"
    out = d.convert()
    assert out.strip().startswith("DROP TABLE IF EXISTS v2s_m6.rep_sales")


def test_datatype_mapping_is_wired_in():
    # a simple string rule proves do_datatype_conversion runs on the output
    ctx = _ctx()
    ctx.datatype = [{"from": "numeric(18,4)", "to": "decimal(18,4)", "match-type": "string"}]
    d = CreateTableDDL(ctx)
    d.parse(REP_SALES_NOPART)
    d.segmented_by = "id"
    out = d.convert()
    assert "decimal(18,4)" in out
    assert "numeric(18,4)" not in out
