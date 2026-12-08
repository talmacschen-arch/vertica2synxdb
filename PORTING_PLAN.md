# Porting plan & progress — vertica2hashdata (Java) → vertica2synxdb (Python)

> **This is a living document.** It is the single source of truth for the port's
> milestone breakdown and progress. **Whenever a milestone's status changes, this
> file is updated in the same commit** (status table + the milestone's detail +
> the Progress log at the bottom).

Reference implementation: the Java tool `vertica2hashdata/command_line_tool`
(~14.3k LOC, 56 files, Java 8). The web service (Spring Boot + bundled React
frontend) is a thin REST wrapper and is **out of scope for now** (see §Scope).

Status legend: ✅ done &nbsp;·&nbsp; 🔵 in progress &nbsp;·&nbsp; ⬜ todo &nbsp;·&nbsp; ⛔ blocked

**Overall progress: 4 / 12 milestones done (M0, M1, M2, M3).**

---

## Milestone summary

| Milestone | Scope | Status | Done on | Commit |
|-----------|-------|--------|---------|--------|
| M0 | Project scaffold, plan, tooling, repo | ✅ | 2026-12-08 | `c4040d1` |
| M1 | `utility/` leaf helpers + regex compat layer | ✅ | 2026-12-08 | `c4040d1` |
| M2 | remaining utilities (logging/file/process) | ✅ | 2026-12-08 | `ab8740d` |
| M3 | common + context + CLI args | ✅ | 2026-12-08 | PR #1, #2 |
| &nbsp;&nbsp;↳ M3a | common + JobContext | ✅ | 2026-12-08 | PR #1 |
| &nbsp;&nbsp;↳ M3b | CmdLineArgs (CLI + JSON config load) | ✅ | 2026-12-08 | PR #2 |
| M4 | connection + system db | 🔵 | 2026-12-08 | branch `feat/m4-connection-sysdb` |
| M5 | SQL process (regex engine, 135 rules) | ⬜ | — | — |
| M6 | schema migration + DDL model | ⬜ | — | — |
| M7 | data migration + gpfdist/vsql/COPY/HDFS | ⬜ | — | — |
| M8 | data comparison | ⬜ | — | — |
| M9 | application (python) migration | ⬜ | — | — |
| M10 | remaining jobs + entrypoint | ⬜ | — | — |
| M11 | e2e validation vs original corpus | ⬜ | — | — |

**Acceptance rule for every milestone:** ported **and** its tests pass. Any
milestone that touches a live DB (M4+) is not "done" on green unit tests alone —
a unit test that seeds its own state does not prove wiring; a smoke run against a
real Vertica/SynxDB is required before marking it done.

---

## Milestone detail

### M0 — Scaffold ✅
- **Goal:** a clonable repo with structure, tooling and this plan.
- **Deliverables:** GitHub repo `talmacschen-arch/vertica2synxdb` (public);
  `src/` layout, `tests/`, README, this plan, `pyproject.toml`,
  `requirements.txt`, `.gitignore`.
- **Acceptance:** repo clones; `pytest` runs.
- **Done:** 2026-12-08.

### M1 — Utility leaf modules + regex compat layer ✅
- **Goal:** port the dependency-free helpers, and build the one place that
  absorbs every Java↔Python regex difference.
- **Java sources:** `utility/{StringUtility, DateUtility, DataUtility,
  SecurityUtility}` + new `java_regex` compat layer.
- **Deliverables:** `src/vertica2synxdb/utility/{java_regex, string_utility,
  date_utility, data_utility, security_utility, log_utility(stub)}.py`;
  pytest suite ported from the JUnit tests.
- **Key correctness points locked:** `$1`→`\g<1>` replacement translation;
  `matches()`→`fullmatch`; AES-256/ECB/PKCS5Padding **byte-compatible** with Java
  (so existing encrypted passwords still decrypt).
- **Acceptance:** JUnit cases ported → **32 passed**.
- **Done:** 2026-12-08.

### M2 — Remaining utilities (logging / file / process) ✅
- **Goal:** port the IO/runtime helpers the job modules depend on.
- **Java sources:** `LogUtility`, `FileUtility`, `FileWriterUtil`,
  `ProcessUtility`, `CheckUtility`, `MessageUtility`.
- **Deliverables:** `log_utility` (run-info/summary/per-job log writers +
  date formatters), `file_utility`, `file_writer_util`, `process_utility`
  (subprocess wrapper, stdout-only, used later by gpfdist/vsql),
  `check_utility`, `message_utility` + tests.
- **Reorg vs Java (deliberate):** `LogUtility.init` no longer creates the
  model/data/python/testdata/gpfdist input-output folders — those are JobContext's
  concern and move to the context/orchestration layer in M3. `init` takes only the
  log paths it needs, so M2 is self-contained. `generate_hdfs_data_delete_cmd`
  takes explicit HDFS params instead of a JobContext (behaviour unchanged).
- **Acceptance:** 25 unit tests pass (log file layout, recursive listing, path
  normalization, column-type file parse, chmod, subprocess capture, ...).
  Suite total **57 passed**.
- **Done:** 2026-12-08.

### M3 — Common + context + CLI args 🔵 (split into M3a / M3b)
- **Goal:** the central config object and the command-line surface.
- **Java sources:** `common/{Job, JobType, JobRunInfo}`, `JobContext` (1061),
  `CmdLineArgs` (2225).
- Split because of size (3.3k LOC): **M3a** = common + JobContext (data holder +
  computed accessors); **M3b** = CmdLineArgs (CLI option parsing + JSON config
  load that populates JobContext).

#### M3a — common + JobContext ✅
- **Deliverables:** `common/{job_type, job, job_run_info}.py`, `context.py`
  (~130 fields + computed accessors: folder paths, compression clause rewrite,
  column-value separator logic, external-table options, schema.table CSV map,
  `task_has_job`) + tests.
- **Acceptance:** 14 unit tests (folder getters, task_has_job, orientation
  validation, compression-clause rewrite branches, separator x01/mc/plain,
  external-table options, whitespace-stripped table names, CSV schema map incl.
  conflict handling). Suite total **71 passed**.
- **Done:** 2026-12-08.

#### M3b — CmdLineArgs ✅
- **Deliverables:** `cli.py` (argparse-based, 123 options), JSON config loader
  (`read_config_file`) with general-config merge (general overrides main),
  source/target warehouse-map population, CLI override layer, password
  decryption, and the config validations.
- **Note:** the input/output folder *creation* is deferred to the entrypoint
  (M10), not here — `cli` only fills the context.
- **Acceptance:** 12 unit tests (config defaults, warehouse-map population, CLI
  override precedence, no-stat-column/row-limit, password decryption, query mode,
  invalid mode/job-type/drop-before-create, missing warehouse, unknown option,
  include-table-file). Suite total **83 passed**. Plus a smoke load of the real
  production config (`v2h-1.0.0.json` + `v2h.json`): job_type/warehouse maps/
  datatype maps/sql-function(85)/partition-rule/metadb/column-type map all parse.
- **Done:** 2026-12-08.

### M4 — Connection + system db 🔵 (first live-DB milestone; live smoke pending)
- **Goal:** connect to source/target/system DBs.
- **Java sources:** `connection/ConnectionPool`, `sysdb/SYSDBCenter`.
- **Deliverables:** `connection.py` (vertica-python for source, psycopg2 for
  SynxDB target), `sysdb.py` (job tracking). **Decision landed here:** H2 system
  db **replaced** — `opengauss`/`postgresql` → psycopg2, `sqlite` → stdlib
  sqlite3, `h2` → rejected with migration guidance. `timestampdiff` (MySQL/H2)
  → dialect-aware `EXTRACT(EPOCH …)` (pg) / `julianday` (sqlite).
- **Done (unit):** `build_connect_spec` is pure (no driver import / I/O) and is
  unit-tested for src/dst/meta — opengauss JDBC-url parse, dest-properties, dst
  post-connect `set warehouse`/`set default_tablespace`, meta password decrypt,
  h2 rejection. `sysdb` is exercised against a **real sqlite** system db (init
  DDL, add/update/query round-trip, operator list, logfile fallback, use_meta_db
  off = no-op). 15 new tests; suite **98 passed**.
- **Acceptance (pending):** real connect to a live Vertica and a live SynxDB; a
  job row written to and read from the system db. **Deferred until the user
  provides connection info** — M4 stays 🔵 (not ✅) until this live smoke passes.
  (See Risk register #1–#3.)

### M5 — SQL process (regex engine, 135 rules) ⬜ (core risk)
- **Goal:** the SQL rewrite engine driven by the JSON rule set.
- **Java sources:** `sqlprocess/{SQLConverter(1941), SQLExecutor(707),
  SQLScriptReader}`.
- **Deliverables:** `sqlprocess/` on top of `java_regex`.
- **Acceptance:** each of the 135 rules regression-tested against the original
  `.expect` corpus (not just the compat-layer unit tests).

### M6 — Schema migration + DDL model ⬜
- **Java sources:** `migrate/schema/**` — `SchemaMigrationJob`, `meta/*`,
  `ddl/*` (CreateTableDDL 570, etc.).
- **Acceptance:** Vertica DDL → SynxDB DDL output matches the Java tool on the
  schema test scripts.

### M7 — Data migration ⬜ (largest module)
- **Java sources:** `migrate/data/DataMigrationJob` (2140), `perf/*`.
- **Scope:** external-table + `gpfdist`, `COPY FROM`, and HDFS paths; parallel
  split via thread pool; `select-vsql` extraction path.
- **Acceptance:** all three load paths run against live DBs; row counts match;
  parallel-split behaviour matches Java.

### M8 — Data comparison ⬜
- **Java sources:** `migrate/compare/DataComparisonJob`.
- **Acceptance:** row-count / value comparison results match Java (reuses
  `data_utility.compare_value` from M1).

### M9 — Application (python) migration ⬜
- **Java sources:** `migrate/application/python/ApplicationPythonMigrationJob`.
- **Acceptance:** embedded-SQL rewrite of customer scripts matches the
  `.expect` corpus under `python_script/`.

### M10 — Remaining jobs + entrypoint ⬜
- **Java sources:** `query/QueryJob`, `transfer/TransferJob`, `testdata/*`,
  `Vertica2Hashdata` (main).
- **Acceptance:** `vertica2synxdb` CLI runs one full task end-to-end.

### M11 — E2E validation vs original corpus ⬜
- **Java sources:** `end_to_end_test/**` (many `.sh` + `.expect`).
- **Acceptance:** key scenarios produce output consistent with the Java tool on
  a live Vertica + SynxDB environment.

---

## Risk register (verify with real data; do not assume)

1. **Vertica driver parity** — `vertica-python` vs the Vertica JDBC driver. Type
   mapping, fetch behaviour, dirty data / `0x00` / invalid UTF-8
   (`unicode_error`), NUMERIC/FLOAT/TIMESTAMPTZ precision (`binary_transfer`).
   Fallback: reuse the `vsql` binary (select-vsql mode). *Verify by M4/M7.*
2. **opengauss target** — Java uses `org.opengauss.Driver`; no equally mature
   Python driver. Confirm whether opengauss targets are still used before porting
   that path. *M4: meta `opengauss` is routed to psycopg2 (PG wire protocol);
   parity vs `org.opengauss.Driver` still needs a live-db check.*
3. **H2 system db** — Java-only embedded DB; replaced in M4 (sqlite / psycopg2;
   h2 rejected). ✅ decision landed; live psycopg2/opengauss smoke still pending.
4. **135 regex rules** — Java `$1` + Java regex syntax vs Python `\g<1>`/`re`.
   Compat layer done (M1); each production rule still needs corpus regression.
   *Verify in M5/M11.*

## Scope

In scope: the `command_line_tool` core. Out of scope for now: `web_service`
(Spring Boot backend + bundled React frontend). The React static bundle is
language-agnostic and can be reused later; the ~9 backend Java files would be
re-done as a thin FastAPI/Flask service as a separate track.

## Conventions

- Each Python module's docstring names the Java class it is ported from.
- `java_regex` centralises every Java→Python regex/replacement difference.
- Tests live in `tests/` and are the correctness oracle; where the Java project
  had a JUnit test, port it to pytest with the same assertions.
- snake_case for functions/vars; the Java class name stays discoverable via the
  module docstring.

---

## Progress log

- **2026-12-08** — M0 + M1 done (`c4040d1`). Repo created
  (`talmacschen-arch/vertica2synxdb`, public). Scaffold + utility leaf modules +
  `java_regex` compat layer. JUnit tests ported to pytest: **32 passed**.
  Plan relabelled to milestone numbering (`55c3795`); plan turned into a living
  progress tracker (`f639a09`).
- **2026-12-08** — M2 done. Ported LogUtility, FileUtility, FileWriterUtil,
  ProcessUtility, CheckUtility, MessageUtility + 25 tests. Suite **57 passed**.
  `LogUtility.init` de-coupled from JobContext folder creation (deferred to M3).
- **2026-12-08** — M3a done (common + JobContext). ~130-field context data holder
  + computed accessors + CSV schema map; common package (JobType/Job/JobRunInfo).
  14 new tests; suite **71 passed**. M3b (CmdLineArgs) still pending.
  First milestone delivered via pull request (PR-per-milestone workflow adopted).
- **2026-12-08** — M3b done (CmdLineArgs). `cli.py`: 123 options, JSON config
  loader + general-config merge, warehouse-map population, CLI override layer,
  password decryption, validations. 12 new tests; suite **83 passed**. Smoke-
  loaded the real production config successfully. Delivered as PR #2 (stacked on
  the M3a branch). M3 complete.
- **2026-12-08** — M4 in progress (🔵). `connection.py` + `sysdb.py` ported.
  H2 replaced: pure `build_connect_spec` for src(vertica-python)/dst(psycopg2)/
  meta(opengauss|postgresql→psycopg2, sqlite→sqlite3, h2→rejected); dialect-aware
  job SQL (`EXTRACT(EPOCH)` vs `julianday`). 15 new tests (spec-building +
  real-sqlite sysdb round-trip); suite **98 passed**. **Live Vertica/SynxDB smoke
  deferred** until the user supplies connection info — M4 not marked ✅ yet.
