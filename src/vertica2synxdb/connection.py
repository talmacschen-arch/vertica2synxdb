"""Database connections, ported from com.hashdata.vt2hd.connection.ConnectionPool.

Three logical endpoints (``location``):
  - ``src``  — source Vertica        -> ``vertica-python``   (dialect ``vertica``)
  - ``dst``  — target SynxDB/postgres -> ``psycopg2``        (dialect ``postgresql``)
  - ``meta`` — the system db (job tracking)

System-db replacement decision (the Java original used H2 / opengauss):
  - ``opengauss`` / ``postgresql`` -> ``psycopg2`` (PG wire protocol; opengauss
    support is the project's known risk #2, to be validated against a live db)
  - ``sqlite``                     -> stdlib ``sqlite3`` (local/dev + unit tests)
  - ``h2``                         -> **rejected** with guidance to switch to
    sqlite or postgresql/opengauss (H2 is JVM-only).

``build_connect_spec`` is pure (no driver import, no I/O) so connection shaping
is unit-testable without a live database; driver modules are imported lazily
only when an actual connection is opened.
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .context import JobContext
from .utility import log_utility, security_utility, string_utility

__all__ = [
    "ConnectSpec", "build_connect_spec", "meta_dialect",
    "get_connection", "get_connection_new",
    "close_connection", "close_connection_new", "close_all_connection",
]

DIALECT_VERTICA = "vertica"
DIALECT_POSTGRES = "postgresql"
DIALECT_SQLITE = "sqlite"


@dataclass
class ConnectSpec:
    driver: str            # "vertica" | "psycopg2" | "sqlite3"
    dialect: str           # DIALECT_*
    kwargs: Dict[str, object] = field(default_factory=dict)
    properties: List[dict] = field(default_factory=list)   # extra dst key/value props
    post_connect_sql: List[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# spec building (pure)                                                        #
# --------------------------------------------------------------------------- #
_JDBC_URL_RE = re.compile(r"^(?:jdbc:)?(\w+)://([^:/]+)(?::(\d+))?/(.+)$")


def _parse_meta_url(metadb: dict):
    """Return (dialect, driver, kwargs) for the system db from its config.

    Selection is by ``metadb-type`` first, then the url scheme.
    """
    url = metadb.get("metadb-url") or ""
    mtype = (metadb.get("metadb-type") or "").lower()

    scheme = ""
    m = _JDBC_URL_RE.match(url)
    if m:
        scheme = m.group(1).lower()

    kind = mtype or scheme
    if kind == "h2" or url.lower().startswith("jdbc:h2"):
        raise NotImplementedError(
            "H2 system db is not supported in the Python port. Set metadb-type to "
            "'sqlite' or 'postgresql'/'opengauss' and metadb-url accordingly."
        )

    if kind == "sqlite" or scheme == "sqlite":
        # sqlite:///abs/path | sqlite://rel | bare path
        if url.startswith("sqlite:///"):
            database = url[len("sqlite:///"):]
        elif url.startswith("sqlite://"):
            database = url[len("sqlite://"):]
        else:
            database = url
        return DIALECT_SQLITE, "sqlite3", {"database": database}

    if kind in ("opengauss", "postgresql", "postgres", "gaussdb") or scheme in ("opengauss", "postgresql"):
        if not m:
            raise ValueError("cannot parse metadb-url [%s]" % url)
        host, port, db = m.group(2), m.group(3), m.group(4)
        kwargs = {"host": host, "dbname": db}
        if port:
            kwargs["port"] = int(port)
        return DIALECT_POSTGRES, "psycopg2", kwargs

    raise ValueError("unsupported metadb-type/url: type=[%s] url=[%s]" % (mtype, url))


def build_connect_spec(ctx: JobContext, location: str) -> ConnectSpec:
    """Shape the connection for ``src`` / ``dst`` / ``meta`` without opening it."""
    loc = location.lower()

    if loc == "src":
        spec = ConnectSpec(driver="vertica", dialect=DIALECT_VERTICA, kwargs={
            "host": ctx.source_host,
            "port": int(ctx.source_port),
            "user": ctx.source_user,
            "password": ctx.source_pwd,
            "database": ctx.source_db_name,
        })
        if string_utility.is_not_empty_string(ctx.source_options):
            spec.kwargs["options"] = ctx.source_options
        return spec

    if loc == "dst":
        spec = ConnectSpec(driver="psycopg2", dialect=DIALECT_POSTGRES, kwargs={
            "host": ctx.dest_host,
            "port": int(ctx.dest_port),
            "user": ctx.dest_user,
            "password": ctx.dest_pwd,
            "dbname": ctx.dest_db_name,
        })
        if string_utility.is_not_empty_string(ctx.dest_options):
            spec.kwargs["options"] = ctx.dest_options
        if ctx.dest_db_properties:
            spec.properties = list(ctx.dest_db_properties)
        # post-connect session settings (as the Java dst branch did)
        if string_utility.is_not_empty_string(ctx.dest_warehouse):
            spec.post_connect_sql.append("set warehouse to %s" % ctx.dest_warehouse)
        if string_utility.is_not_empty_string(ctx.tablespace_name):
            spec.post_connect_sql.append("set default_tablespace to %s" % ctx.tablespace_name)
        return spec

    if loc == "meta":
        metadb = ctx.metadb
        if metadb is None:
            raise ValueError("metadb config is missing")
        dialect, driver, kwargs = _parse_meta_url(metadb)
        user = metadb.get("metadb-user")
        raw_pwd = metadb.get("metadb-pwd")
        pwd = security_utility.do_decrypt(raw_pwd) if (ctx.password_encrypted and raw_pwd) else raw_pwd
        spec = ConnectSpec(driver=driver, dialect=dialect, kwargs=dict(kwargs))
        if driver == "psycopg2":
            if user is not None:
                spec.kwargs["user"] = user
            if pwd is not None:
                spec.kwargs["password"] = pwd
        return spec

    raise ValueError("invalid value: " + location)


def meta_dialect(ctx: JobContext) -> str:
    """Dialect of the system db (used by sysdb to pick portable SQL)."""
    return build_connect_spec(ctx, "meta").dialect


# --------------------------------------------------------------------------- #
# opening + pool                                                              #
# --------------------------------------------------------------------------- #
_pool: Dict[str, object] = {}


def _open(spec: ConnectSpec):
    log_utility.print_run_info_f(
        "open conn, driver [%s], kwargs [%s] (password hidden)\n",
        spec.driver, {k: ("***" if k == "password" else v) for k, v in spec.kwargs.items()})

    if spec.driver == "vertica":
        import vertica_python  # lazy
        conn = vertica_python.connect(**spec.kwargs)
    elif spec.driver == "psycopg2":
        import psycopg2  # lazy
        kw = dict(spec.kwargs)
        for prop in spec.properties:
            kw.setdefault("options", "")
            # libpq runtime params go through options "-c key=value"
            kw["options"] = (kw["options"] + " -c %s=%s" % (prop["key"], prop["value"])).strip()
        conn = psycopg2.connect(**kw)
        conn.autocommit = True  # match JDBC default auto-commit
    elif spec.driver == "sqlite3":
        import sqlite3  # lazy
        conn = sqlite3.connect(spec.kwargs["database"], isolation_level=None)  # autocommit
    else:
        raise ValueError("unknown driver: " + spec.driver)

    for sql in spec.post_connect_sql:
        log_utility.print_run_info_f("start, execute sql [%s] \n", sql)
        cur = conn.cursor()
        try:
            cur.execute(sql)
        finally:
            cur.close()

    return conn


def get_connection_new(ctx: JobContext, location: str):
    """Open a fresh connection (thread-safe; not pooled)."""
    return _open(build_connect_spec(ctx, location))


def get_connection(ctx: JobContext, location: str):
    """Return a pooled connection for ``location``, opening it on first use.

    Not thread-safe (mirrors the Java original); use get_connection_new for
    per-thread connections.
    """
    conn = _pool.get(location)
    if conn is None:
        conn = get_connection_new(ctx, location)
        _pool[location] = conn
    return conn


def close_connection_new(conn) -> None:
    if conn is not None:
        conn.close()
        log_utility.print_run_info_f("close conn: [%s] \n", conn)


def close_connection(ctx: JobContext, location: str) -> None:
    conn = _pool.get(location)
    if conn is not None:
        close_connection_new(conn)
        _pool[location] = None


def close_all_connection() -> None:
    for location in ("src", "dst"):
        conn = _pool.get(location)
        if conn is not None:
            close_connection_new(conn)
            _pool[location] = None
