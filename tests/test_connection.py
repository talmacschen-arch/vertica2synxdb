"""Tests for connection.build_connect_spec (pure connection shaping)."""

import pytest

from vertica2synxdb import connection
from vertica2synxdb.context import JobContext
from vertica2synxdb.utility import security_utility


def test_src_spec():
    c = JobContext()
    c.source_host, c.source_port, c.source_user = "vhost", "5433", "dbadmin"
    c.source_pwd, c.source_db_name = "pw", "VMart"
    spec = connection.build_connect_spec(c, "src")
    assert spec.driver == "vertica"
    assert spec.dialect == connection.DIALECT_VERTICA
    assert spec.kwargs == {"host": "vhost", "port": 5433, "user": "dbadmin",
                           "password": "pw", "database": "VMart"}


def test_src_spec_with_options():
    c = JobContext()
    c.source_host, c.source_port, c.source_user = "h", "5433", "u"
    c.source_pwd, c.source_db_name, c.source_options = "p", "db", "label=x"
    spec = connection.build_connect_spec(c, "src")
    assert spec.kwargs["options"] == "label=x"


def test_dst_spec_with_properties_and_post_connect():
    c = JobContext()
    c.dest_host, c.dest_port, c.dest_user = "dhost", "5432", "gpadmin"
    c.dest_pwd, c.dest_db_name = "pw2", "hd"
    c.dest_warehouse = "wh01"
    c.tablespace_name = "ts1"
    c.dest_db_properties = [{"key": "preferQueryMode", "value": "simple"}]
    spec = connection.build_connect_spec(c, "dst")
    assert spec.driver == "psycopg2"
    assert spec.dialect == connection.DIALECT_POSTGRES
    assert spec.kwargs == {"host": "dhost", "port": 5432, "user": "gpadmin",
                           "password": "pw2", "dbname": "hd"}
    assert spec.properties == [{"key": "preferQueryMode", "value": "simple"}]
    assert spec.post_connect_sql == ["set warehouse to wh01", "set default_tablespace to ts1"]


def test_dst_spec_no_warehouse_no_tablespace():
    c = JobContext()
    c.dest_host, c.dest_port, c.dest_db_name = "h", "5432", "hd"
    spec = connection.build_connect_spec(c, "dst")
    assert spec.post_connect_sql == []


def test_meta_spec_opengauss():
    c = JobContext()
    c.metadb = {"metadb-type": "opengauss",
                "metadb-url": "jdbc:opengauss://192.168.177.117:5432/vt2hd",
                "metadb-user": "user1", "metadb-pwd": "plainpw"}
    spec = connection.build_connect_spec(c, "meta")
    assert spec.driver == "psycopg2"
    assert spec.dialect == connection.DIALECT_POSTGRES
    assert spec.kwargs == {"host": "192.168.177.117", "dbname": "vt2hd",
                           "port": 5432, "user": "user1", "password": "plainpw"}
    assert connection.meta_dialect(c) == connection.DIALECT_POSTGRES


def test_meta_spec_password_decrypt():
    enc = security_utility.do_encrypt("secret")
    c = JobContext()
    c.password_encrypted = True
    c.metadb = {"metadb-type": "opengauss",
                "metadb-url": "jdbc:opengauss://h:5432/db",
                "metadb-user": "u", "metadb-pwd": enc}
    spec = connection.build_connect_spec(c, "meta")
    assert spec.kwargs["password"] == "secret"


def test_meta_spec_sqlite():
    c = JobContext()
    c.metadb = {"metadb-type": "sqlite", "metadb-url": "sqlite:///tmp/meta.db"}
    spec = connection.build_connect_spec(c, "meta")
    assert spec.driver == "sqlite3"
    assert spec.dialect == connection.DIALECT_SQLITE
    assert spec.kwargs == {"database": "tmp/meta.db"}

    c.metadb = {"metadb-type": "sqlite", "metadb-url": "/var/lib/vt2hd.db"}
    spec = connection.build_connect_spec(c, "meta")
    assert spec.kwargs == {"database": "/var/lib/vt2hd.db"}


def test_meta_spec_h2_rejected():
    c = JobContext()
    c.metadb = {"metadb-type": "h2", "metadb-url": "jdbc:h2:tcp://localhost/~/vt2hd"}
    with pytest.raises(NotImplementedError):
        connection.build_connect_spec(c, "meta")


def test_invalid_location():
    c = JobContext()
    with pytest.raises(ValueError):
        connection.build_connect_spec(c, "nowhere")
