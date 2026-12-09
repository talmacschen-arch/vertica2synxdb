"""Tests for the SQLExecutor execute primitives (M6b).

Driven against an in-memory sqlite connection (monkeypatching the connection
layer), which exposes the same DB-API surface the primitives rely on
(cursor.execute / rowcount / description / fetchone). Verifies business intent:
execute returns the affected-row count, get_row_count returns a scalar query
result, execute_others reports whether a result set is present, and execute_sqls
runs every statement on one connection while skipping blank ones (so the dropped
objects the converter emits as '' never reach the driver as an empty query).
"""

import sqlite3

import pytest

from vertica2synxdb.context import JobContext
from vertica2synxdb.sqlprocess import executor
from vertica2synxdb import connection


@pytest.fixture
def sqlite_conn(monkeypatch):
    conn = sqlite3.connect(":memory:", isolation_level=None)  # autocommit
    monkeypatch.setattr(connection, "get_connection", lambda ctx, loc: conn)
    yield conn
    conn.close()


def _ctx():
    return JobContext()


def test_execute_returns_rowcount(sqlite_conn):
    executor.execute(_ctx(), "dst", "CREATE TABLE t (a int, b text)")
    n = executor.execute(_ctx(), "dst", "INSERT INTO t VALUES (1,'x'),(2,'y'),(3,'z')")
    assert n == 3


def test_get_row_count_scalar(sqlite_conn):
    executor.execute(_ctx(), "dst", "CREATE TABLE t (a int)")
    executor.execute(_ctx(), "dst", "INSERT INTO t VALUES (1),(2),(3),(4)")
    assert executor.get_row_count(_ctx(), "dst", "SELECT count(*) FROM t") == 4


def test_get_row_count_no_rows_returns_minus_one(sqlite_conn):
    executor.execute(_ctx(), "dst", "CREATE TABLE t (a int)")
    # a query that yields no row -> -1 (Java: tableTotalCount stays -1)
    assert executor.get_row_count(_ctx(), "dst", "SELECT a FROM t WHERE a = 99") == -1


def test_execute_others_true_for_resultset_false_for_ddl(sqlite_conn):
    # DDL: no result set
    assert executor.execute_others(_ctx(), "dst", "CREATE TABLE t (a int)") is False
    # SELECT: has a result set
    assert executor.execute_others(_ctx(), "dst", "SELECT 1") is True


def test_execute_sqls_runs_all_and_skips_blanks(sqlite_conn):
    sqls = [
        "CREATE TABLE t (a int)",
        "",                       # dropped-object placeholder -> skipped
        "   \n  ",                # whitespace-only -> skipped
        "INSERT INTO t VALUES (1)",
        "INSERT INTO t VALUES (2)",
    ]
    last = executor.execute_sqls(_ctx(), "dst", sqls)
    assert last == 1  # last executed statement inserted 1 row
    assert executor.get_row_count(_ctx(), "dst", "SELECT count(*) FROM t") == 2


def test_execute_sqls_blank_only_list_returns_minus_one(sqlite_conn):
    assert executor.execute_sqls(_ctx(), "dst", ["", "  ", "\n"]) == -1


def test_execute_sqls_skips_comment_only_statements(sqlite_conn):
    # comment-only blocks (what RawDDL passes through) must not reach the driver
    # (a real driver raises "can't execute an empty query" on them)
    sqls = [
        "-- a banner line",
        "-- another\n-- continued",
        "CREATE TABLE t (a int)",
        "INSERT INTO t VALUES (1)",
    ]
    assert executor.execute_sqls(_ctx(), "dst", sqls) == 1
    assert executor.get_row_count(_ctx(), "dst", "SELECT count(*) FROM t") == 1


def test_execute_sqls_keeps_inline_trailing_comment(sqlite_conn):
    # a code line with a trailing -- comment is NOT comment-only -> still executed
    executor.execute_sqls(_ctx(), "dst", ["CREATE TABLE t (a int) -- inline\n"])
    assert executor.get_row_count(_ctx(), "dst", "SELECT count(*) FROM t") == 0


def test_execute_new_opens_and_closes(monkeypatch):
    opened = sqlite3.connect(":memory:", isolation_level=None)
    closed = {"v": False}
    monkeypatch.setattr(connection, "get_connection_new", lambda ctx, loc: opened)

    def _close(conn):
        closed["v"] = True  # don't actually close so we can assert afterwards
    monkeypatch.setattr(connection, "close_connection_new", _close)

    n = executor.execute_new(_ctx(), "dst", "CREATE TABLE t (a int)")
    assert n == -1            # DDL rowcount
    assert closed["v"] is True  # the fresh connection was closed
    opened.close()
