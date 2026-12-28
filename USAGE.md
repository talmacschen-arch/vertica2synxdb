# vertica2synxdb — User Guide

A command-line tool that migrates **schema, data and embedded-SQL Python scripts**
from **Vertica** to **SynxDB** (Apache Cloudberry lineage).

This guide covers how to install it, write its configuration file, and run each
job type. For the history of the Python port and its test coverage see
[`PORTING_PLAN.md`](PORTING_PLAN.md); for a short project overview see
[`README.md`](README.md).

> **Scope.** This is phase-1 functionality: the migration jobs (model / data /
> compare / python) and their offline and online paths. The `testdata`, `query`
> and `transfer` job types are dispatched but are outside this guide.

---

## 1. What it does

The tool runs one or more **jobs** against a **source warehouse** (a Vertica
connection) and a **target warehouse** (a SynxDB connection), both named in a
configuration file:

| Job (`--job-type`) | What it does |
| --- | --- |
| `model`   | Convert Vertica DDL to SynxDB DDL and (online) create the tables on the target. |
| `data`    | Extract table data from Vertica and load it into SynxDB. |
| `compare` | Verify a migrated table (row count / per-column values) between source and target. |
| `python`  | Rewrite embedded SQL inside customer Python scripts using the regex rule engine (offline only). |

A job runs in one of two **modes** (`--mode`):

- **`offline`** — produce artifacts on disk (e.g. converted DDL or Python
  scripts). No target connection is required for `model`; `python` is always
  offline.
- **`online`** — connect to the databases and apply the migration (create
  tables, load data, compare).

> **`data` always runs a `compare` afterwards.** Like the original tool, an online
> `data` job is immediately followed by a data comparison of the same table(s).

---

## 2. Installation

Requirements: **Python ≥ 3.8**, plus the external binaries the data path reuses
(`gpfdist`, and `vsql` for the `select-vsql` read way).

```bash
pip install -r requirements.txt
# optional: install the console entry point
pip install -e .
```

Two equivalent ways to invoke it:

```bash
# module form (no install needed; set PYTHONPATH to the src tree)
PYTHONPATH=src python -m vertica2synxdb --config <file> --job-type <...> ...

# console script (after `pip install -e .`)
vertica2synxdb --config <file> --job-type <...> ...
```

The examples below use the module form.

---

## 3. The configuration file

`--config <path>` is required. It points at a JSON file (e.g. `v2h-1.0.0.json`)
that holds global defaults and the named warehouse connections. Working example
configs (with passwords redacted) live under
[`tests/fixtures/java_e2e/config/`](tests/fixtures/java_e2e/config/) — copy one as
a starting point. **Companion files referenced inside it are resolved relative to
the config file's own directory**, so keep them together:

```
config/
  v2h-1.0.0.json          # the --config file
  v2h.json                # general-config-file  (regex/partition rules)
  columns_list_inhouse.txt# column-datatype-file
  模型归属对应关系_*.csv    # schema-table-name-map-config-file (optional)
```

### 3.1 Top-level keys (global defaults)

These set defaults for every job; most can be overridden per run on the command
line. Common ones:

| Key | Meaning |
| --- | --- |
| `job-type`, `mode` | Default job type(s) and mode. |
| `data-migration-way` | Default read way (see §5.2). |
| `general-config-file` | Companion JSON with the conversion rules (regex, partition handling). |
| `column-datatype-file` | Companion type-mapping list. |
| `schema-table-name-map-config-file` | Optional `warehouse:csv,warehouse:csv` list that maps source schema/tables to target names. |
| `folder-root`, `folder-subdir`, `input-folder-*`, `output-folder-*`, `log-folder` | Where artifacts and logs are written. |
| `password-encrypted` | `true` if the stored passwords are encrypted. |

### 3.2 Warehouses

Connections live in two maps and are chosen **by name** at run time with
`--source-warehouse` / `--target-warehouse`:

```jsonc
{
  "source-warehouse-map": {
    "my_vertica": {
      "source-host": "10.0.0.10", "source-port": "5433",
      "source-user": "dbadmin",  "source-pwd": "...", "source-db": "vdb"
    }
  },
  "target-warehouse-map": {
    "my_synxdb": {
      "dest-host": "10.0.0.20", "dest-port": "5432",
      "dest-db": "mydb", "dest-user": "gpadmin", "dest-pwd": "...",
      "schema-name": "myschema",
      "do-schema-map-in-script": "true"
    }
  }
}
```

The connection fields are read from the selected warehouse entry. The HDFS
settings (`hdfs-host`, `hdfs-port`, …) may also be set on the source warehouse.

### 3.3 Passwords

Passwords come from the selected warehouse entry (`source-pwd` / `dest-pwd`), and
can be overridden on the command line with `--source-pwd` / `--dest-pwd`. Set
`password-encrypted: "true"` when the stored values are encrypted. The
`select-vsql` read way takes the source password from the `VSQL_PASSWORD`
environment variable, so it is never placed on the `vsql` command line.

> Do not commit real passwords. Keep a redacted config in the repo and supply
> secrets at run time (CLI flags or a local, uncommitted config).

---

## 4. Quick start

**Convert DDL offline** (no target connection needed):

```bash
PYTHONPATH=src python -m vertica2synxdb \
  --config config/v2h-1.0.0.json \
  --job-type model --mode offline \
  --source-warehouse my_vertica --target-warehouse my_synxdb \
  --include-table myschema.mytable
```

The converted SynxDB DDL is written under the configured `output-folder-model`.

---

## 5. Job types in detail

### 5.1 `model` — schema migration

Converts one or more tables' DDL. Online, it also creates the tables on the
target.

Useful options:

| Option | Meaning |
| --- | --- |
| `--include-table <schema.table>` | Table(s) to migrate (repeat, or use `--include-table-file`). |
| `--target-table <name>` | Override the target table name. |
| `--table-distribution-column <col>` | Set the SynxDB distribution key. |
| `--table-partition-column <col>` | Partition the target table by this column. |
| `--orientation <row\|column>` | Target storage orientation. |
| `--drop-before-create true` | Drop the target table before creating it. |
| `--create-schema-if-not-exist true` | Create the target schema if missing. |
| `--do-add-collateC <true\|false>` | Add `COLLATE "C"` to character columns. |

### 5.2 `data` — data migration

Reads table data from Vertica and loads it into SynxDB. The **read way** is set
with `--data-migration-way` (default, if omitted: `select-together`):

| `--data-migration-way` | Read path |
| --- | --- |
| *(omitted)* / `select-together` | Read via the Python driver, client-buffered. |
| `select-fetch` | Read via a server-side cursor (streamed). |
| `select-vsql` | Read via the `vsql` CLI (bypasses the Python text decode; use for binary/dirty data). |
| `hdfs` | Export to Parquet on HDFS, then read it in through `datalake_fdw`. |

Incremental / partitioned loads and cleanup:

| Option | Meaning |
| --- | --- |
| `--stat-column <col>` / `--stat-column-value <v>` | Migrate only the slice where the stat column equals the value (e.g. a day/month/year partition). |
| `--data-split-column <col>` / `--data-split-column-expression-file <f>` | Split the extract into parallel chunks. |
| `--data-parallel-min` / `--data-parallel-max` | Parallelism bounds. |
| `--truncate-before-load` / `--delete-before-load` / `--clean-partition-before-load` | How to clear the target before loading. |
| `--load-with-copy-from true` | Load with `COPY FROM` instead of the gpfdist external table. |
| `--column-value-separator <x02\|\|\|...>` | Field separator for the extract (use a non-colliding one for dirty data). |

Dirty / binary data:

| Option | Meaning |
| --- | --- |
| `--do-replace-0x00 true` / `--replace-0x00-to <s>` | Replace NUL bytes on the way in. |
| `--do-replace-0x01 true` / `--replace-0x01-to <s>` | Replace 0x01 bytes. |
| `--extable-create-encoding <enc>` | External-table encoding (e.g. `LATIN1`) for byte data that is not valid UTF-8. |

HDFS way (`--data-migration-way hdfs`):

| Option | Meaning |
| --- | --- |
| `--hdfs-host` / `--hdfs-port` | HDFS RPC endpoint for read-in. |
| `--hdfs-folder-root` | Base HDFS path for the exported Parquet. |
| `--hdfs-folder-root-cluster-name <host:9870>` | **Required if the source has no default namenode** — the webhdfs endpoint for the export. |
| `--hdfs-tabledata-clean-action execute` | Clean a stale export directory before exporting (export only creates, it does not overwrite). |

### 5.3 `compare` — data comparison

Verifies a table between source and target (run automatically after `data`, or on
its own):

| Option | Meaning |
| --- | --- |
| `--compare-type <...>` | What to compare (e.g. row count vs. values). |
| `--compare-column <col>` | Column(s) to compare. |
| `--compare-algorithm <...>` | Comparison algorithm. |
| `--compare-lastN <n>` | Compare the last *N* rows. |
| `--stat-column` / `--stat-column-value` | Restrict the comparison to a slice, matching the data load. |

### 5.4 `python` — application-script migration (offline)

Rewrites embedded SQL inside customer Python scripts. Always offline.

| Option | Meaning |
| --- | --- |
| `--include-python <name>` | Convert only the named script (omit to convert every `*.py` in the input tree). |
| `--python-lib-filepath <f>` | Shared helper library emitted alongside the converted scripts. |
| `--manual-python-dir <dir>` | Directory of hand-written (pass-through) scripts. |

Input scripts are read from the configured `input-folder-python`; converted
scripts are written to `output-folder-python`.

**Review `conversion_check.txt` in the output folder after every run.** Only SQL
written as `verticasql` / `verticasql_check` with a `'''` string is converted. The
report lists, by file and line, SQL strings that were *not* converted (`"""` or
`f'''` strings, other variable names, `verticasql +=`, direct `cursor.execute(...)`),
Vertica-only syntax still present in the converted scripts, and comparisons or calculations
that mix types the target does not convert (varchar with number, for example), for columns whose
type is in a `CREATE TABLE` of the script or in `column-datatype-file`. It also lists temporary
tables without a distribution key, which can be slow. The same lines appear
in the log as `[WARN]`. The check only reports: the job result and exit code are
unchanged. It cannot recognise SQL glued together from short fragments, and does not
check hand-written scripts from `--manual-python-dir`.

---

## 6. Combining jobs

`--job-type` accepts a comma-separated list; the jobs run in order
(`model` → `data` → `compare` → `python`). For example, migrate the schema, then
the data, then verify — in one invocation:

```bash
PYTHONPATH=src python -m vertica2synxdb \
  --config config/v2h-1.0.0.json \
  --job-type model,data --mode online \
  --source-warehouse my_vertica --target-warehouse my_synxdb \
  --include-table myschema.mytable \
  --stat-column statis_date --stat-column-value 20231122
```

(`data` triggers the follow-up `compare` automatically.)

---

## 7. More examples

**Data migration over HDFS**

```bash
PYTHONPATH=src python -m vertica2synxdb \
  --config config/v2h-1.0.0.json \
  --job-type data --mode online \
  --source-warehouse my_vertica --target-warehouse my_synxdb \
  --include-table myschema.mytable \
  --data-migration-way hdfs \
  --hdfs-host 10.0.0.30 --hdfs-port 9000 \
  --hdfs-folder-root /tmp/v2s_export \
  --hdfs-folder-root-cluster-name 10.0.0.30:9870 \
  --hdfs-tabledata-clean-action execute
```

**Migrate dirty data containing NUL bytes**

```bash
PYTHONPATH=src python -m vertica2synxdb \
  --config config/v2h-1.0.0.json \
  --job-type data --mode online \
  --source-warehouse my_vertica --target-warehouse my_synxdb \
  --include-table myschema.dirty_table \
  --data-migration-way select-vsql \
  --extable-create-encoding LATIN1
```

**Convert a single Python script**

```bash
PYTHONPATH=src python -m vertica2synxdb \
  --config config/v2h-1.0.0.json \
  --job-type python \
  --source-warehouse my_vertica --target-warehouse my_synxdb \
  --include-python my_customer_script
```

---

## 8. Notes & gotchas

- **Companion files are resolved against the `--config` directory**, not the
  current directory. Keep `v2h.json`, the column-datatype list and any schema-map
  CSVs next to the config file.
- **Stat-column values are strings on SynxDB.** When a stat column is stored as
  `varchar` on the target, its value must be quoted in comparisons/filters (the
  tool handles this; mentioned here because SynxDB/PostgreSQL will not implicitly
  cast `varchar = integer`, unlike some Vertica/HashData setups).
- **HDFS export only creates, it does not overwrite.** Use
  `--hdfs-tabledata-clean-action execute` to clear a stale export directory, and
  set `--hdfs-folder-root-cluster-name` when the source has no default namenode.
- **Binary / non-UTF-8 data**: prefer `--data-migration-way select-vsql` (it
  bypasses the Python driver's text decode) together with
  `--extable-create-encoding LATIN1` and/or the `--do-replace-0x00` /
  `--do-replace-0x01` options.
- **See the full flag list** in [`src/vertica2synxdb/cli.py`](src/vertica2synxdb/cli.py)
  (`_VALUED_OPTIONS` / `_FLAG_OPTIONS`); passing `--help` prints every option.

---

## 9. Testing

```bash
# offline suite (no database) — the correctness oracle
PYTHONPATH=src python -m pytest -q

# live end-to-end (needs a real source + target; env-driven, no secrets on disk)
PYTHONPATH=src python tests/e2e_init_source.py        # seed the source once
PYTHONPATH=src python tests/e2e_m11.py c1 c2 c3 d e   # run scenario groups
```

See [`README.md`](README.md#running-the-tests) for the live-test environment
variables.
