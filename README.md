# vertica2synxdb

A database migration tool from **Vertica** to **SynxDB** (Apache Cloudberry lineage).

This is a **Python 3 port** of the predecessor Java migration tool, migrated
**module by module**, keeping behavioural parity with the original and validating
each module against ported unit tests and the original end-to-end scenario corpus.

> Status: **port complete.** All code milestones (M0–M10.1) and the full live-DB
> end-to-end validation (M11a–M11e) are done and merged. The offline suite is
> **green (476 passed)**, and every job type — model / data / compare / python /
> offline — is validated live against **Vertica 25.3** (source) and **SynxDB4
> 4.5.5** (Apache Cloudberry lineage, target), including the HDFS data path. The
> only intentionally-skipped item is the Enterprise **4X** (disaggregated) target
> variant — N/A for the MPP target and lacking a 4X test environment. See
> [`PORTING_PLAN.md`](PORTING_PLAN.md) for the per-milestone history.

## What the tool does

A command-line orchestration tool that moves schema, data and application
(Python) scripts from Vertica to SynxDB:

- **model / schema migration** — convert Vertica DDL to SynxDB DDL
- **data migration** — extract from Vertica, load into SynxDB (via external
  table + `gpfdist`, `COPY FROM`, or HDFS)
- **data comparison** — row-count / value verification after migration
- **application (python) migration** — rewrite embedded SQL inside customer
  Python scripts using a regex rule engine
- supporting jobs: testdata, query, transfer

Online and offline modes are both supported.

For how to install, configure and run it, see the **[User Guide](USAGE.md)**.

## Why a Python port

The original is a glue tool (JDBC + subprocess + regex + file IO); none of that
is Java-specific. Vertica ships an official Python 3 driver
([`vertica-python`](https://github.com/vertica/vertica-python), Apache-2.0,
Python 3.8–3.13), and SynxDB is reached with `psycopg2`/`psycopg`. The external
binaries (`gpfdist`, `vsql`) are reused as-is.

## Requirements

- Python >= 3.8
- See [`requirements.txt`](requirements.txt)

## Layout

```
src/vertica2synxdb/      # the package (ported module by module)
  utility/               # leaf helpers (ported first; have unit tests)
tests/                   # pytest suite — the correctness oracle
config/                  # reference config (regex rules, partition rules, ...)
PORTING_PLAN.md          # phased plan + status
```

## Running the tests

### Offline suite (default — no database needed)

```bash
pip install -e ".[test]"
python -m pytest -q
```

This is the correctness oracle: ~480 tests, including byte-exact regressions of
the model-DDL and python-script conversion against the original Java tool's
`.expect` fixtures (corrected where the Java output was not valid target SQL, see
`tests/test_conversion_rule_fixes.py`). This includes the full corpus run (the real
3694-row schema-table map over every customer script).

CI runs this suite on every pull request. `tests/test_compat_functions.py` needs a
PostgreSQL 14 or SynxDB4 database and is skipped without one; to run it, set
`V2S_TEST_PG` to a libpq connection string (it changes nothing in the database).

### Live end-to-end (opt-in — needs real source + target)

The Java shell end-to-end harness is ported to `tests/e2e_m11.py` (not collected
by pytest; file name is `e2e_*`). Every connection field is read from the
environment — nothing about the environment is hard-coded, and no password is
written to disk. First seed the source tables once, then run scenarios (or a whole
group, e.g. `e`):

```bash
# connection env (source = Vertica, target = SynxDB)
export V2S_SRC_HOST=... V2S_SRC_PORT=... V2S_SRC_USER=... V2S_SRC_DB=... V2S_SRC_PWD=...
export V2S_DST_HOST=... V2S_DST_PORT=... V2S_DST_USER=... V2S_DST_DB=... V2S_DST_PWD=...

PYTHONPATH=src python tests/e2e_init_source.py        # build + seed the source tables
PYTHONPATH=src python tests/e2e_m11.py c1 c2 c3 d e   # run scenario groups
PYTHONPATH=src python tests/e2e_m11.py matrix        # the data scripts under 11 configurations (about 20 minutes)
PYTHONPATH=src python tests/e2e_python_app.py        # convert a python script and run it on the target
PYTHONPATH=src python tests/e2e_python_sql.py        # compare converted SQL with the original on both databases
```
