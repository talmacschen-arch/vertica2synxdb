# vertica2synxdb

A database migration tool from **Vertica** to **SynxDB** (Cloudberry/HashData lineage).

This is a **Python 3 port** of the Java tool `vertica2hashdata`. It is being
migrated **module by module**, keeping behavioural parity with the original and
validating each module against ported unit tests and the original end-to-end
scenario corpus.

> Status: **in progress.** See [`PORTING_PLAN.md`](PORTING_PLAN.md) for the phased
> plan and what is done vs. pending.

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

```bash
pip install -r requirements.txt
PYTHONPATH=src python -m pytest -q
```

## Relationship to the original

The Java source `vertica2hashdata` is the reference implementation. Each Python
module names the Java class it is ported from in its module docstring, so the
two can be cross-checked.
