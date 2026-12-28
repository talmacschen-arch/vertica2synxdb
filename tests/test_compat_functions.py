"""sql/vertica_compat_functions.sql against results recorded on Vertica 25.3.

Needs a PostgreSQL 14 or SynxDB4 database: V2S_TEST_PG is a libpq connection string. The
functions are installed in a transaction that is rolled back. CI always sets it.
"""
import datetime
import json
import os

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_SQL = os.path.join(_HERE, "..", "sql", "vertica_compat_functions.sql")
_EXPECTED = os.path.join(_HERE, "fixtures", "compat_functions.json")

pytestmark = pytest.mark.skipif(not os.environ.get("V2S_TEST_PG"), reason="V2S_TEST_PG is not set")


def normalize(value):
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return "%.15g" % (float(value) + 0.0)      # the Vertica driver transfers 15 digits


@pytest.fixture(scope="module")
def cursor():
    import psycopg2
    connection = psycopg2.connect(os.environ["V2S_TEST_PG"])
    try:
        cur = connection.cursor()
        with open(_SQL, encoding="utf-8") as f:
            sql = f.read()
        assert sql.count("BEGIN;") == sql.count("COMMIT;") == 1
        cur.execute(sql.replace("BEGIN;", "").replace("COMMIT;", ""))
        cur.execute("set local time zone 'Asia/Shanghai'")
        yield cur
    finally:
        connection.rollback()
        connection.close()


def test_same_result_as_vertica(cursor):
    import psycopg2
    with open(_EXPECTED, encoding="utf-8") as f:
        cases = json.load(f)
    assert len(cases) > 400
    different = []
    for case in cases:
        cursor.execute("savepoint one")
        try:
            cursor.execute(case["sql"])
            actual = [normalize(v) for v in cursor.fetchone()]
        except psycopg2.Error as e:
            cursor.execute("rollback to savepoint one")
            actual = "error"
            if case["vertica"] != "error":
                actual = "error: %s" % str(e).splitlines()[0]
        if actual != case["vertica"]:
            different.append((case["sql"], case["vertica"], actual))
    assert not different, "\n".join("%s\n  Vertica %s\n  here    %s" % d for d in different)


def test_integer_argument_of_trunc_keeps_all_digits(cursor):
    cursor.execute("select trunc(9007199254740993, 2)::text, pg_typeof(trunc(7, 1))::text")
    assert cursor.fetchone() == ("9007199254740993.00", "numeric")
