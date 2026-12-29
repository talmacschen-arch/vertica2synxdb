# Porting plan & progress — Java migration tool → vertica2synxdb (Python)

> **This is a living document.** It is the single source of truth for the port's
> milestone breakdown and progress. **Whenever a milestone's status changes, this
> file is updated in the same commit** (status table + the milestone's detail +
> the Progress log at the bottom).

Reference implementation: the predecessor Java tool `command_line_tool`
(~14.3k LOC, 56 files, Java 8). The web service (Spring Boot + bundled React
frontend) is a thin REST wrapper and is **out of scope for now** (see §Scope).

Status legend: ✅ done &nbsp;·&nbsp; 🔵 in progress &nbsp;·&nbsp; ⬜ todo &nbsp;·&nbsp; ⛔ blocked

**Overall progress: 12 / 12 code milestones done — M0–M10.1 all merged to main. M11 (live-DB e2e) is COMPLETE — sub-milestones a–e all done; the `_4x` Enterprise variant is N/A. History (as last worked): M11 (live-DB e2e) was IN PROGRESS: M11a + M11b + M11c-1 + M11c-1b + M11c-2 + M11c-2b + M11c-3a + M11c-3b + M11c-3c done (M11c-3 complete). M11a = e2e harness + `empty_table`; M11b = source-init (`tests/e2e_init_source.py`, builds+seeds the source tables Java only ever built by hand) + the first REAL-DATA `commu_day` model→data→compare pipeline, live-green against Vertica 25.3 + Cloudberry 2.5.5 db1test_synxdb (gpfdist load, real compare). Two more real port bugs fixed (both Java-`null`-stringify class): `get_input_folder_data_hdfs` None+str, and the entrypoint not creating the gpfdist/model/data IO folders — the latter also **closes the M10.1 gap** via new `__main__.init_io_folders`. Target UDF pack (add/drop_partition, pg_partitions view, …) verified live on db1test_synxdb — the M11a partition-helper risk is resolved. Default suite 306 passed, 12 skipped; `empty_table` + `commu_day` both live-PASS. M11c-1 = the pass-through (schema = source) slice: 8 model→data→compare scenarios live-green (`e2e_m11.py c1`), + one more real port bug fixed (`_load_with_gpfdist` dropped Java's `select-vsql`→HEADER-off guard, so vsql loads skipped the first data row 100→99). Target binary now SynxDB4 4.5.5-rc.4 (was an earlier Cloudberry-based build; v4x still False). M11c-1b = schema-MAP remap (mechanism A: `schema-name` collapse csapdws→csapXXX, and root `schema-map` JSON xx1→yy1) — 2 model→data→compare scenarios live-green, tables land in the remapped target schema (no product change; pure coverage). M11c-2 = the data-path flag slice: 4 scenarios (batch-size, separator, extra-where, data-split) live-green, model-once then N idempotent data+compare runs (19 data / 38 compare PASS). M11c-2b = the model-only slice: 3 scenarios (drop-before-create true/default/rename semantics, --orientation column, target-wider-than-source) live-green, catalog/behaviour-verified (not the Enterprise `\d` expects); rename count + ao_row/ao_column baselined live on SynxDB4. M11c-3b = the dirty negative-path slice: `scenario_data_dirty` (0x01, nine pass variants, count 6) + `scenario_data_dirty_2` (0x00, LATIN1 ext-encoding, count 13) live-green via a new pass/fail-aware step runner `_run_expect`. One documented divergence: the 0x00 `x02` step FAILs here (vertica_python strict-UTF-8 `0xff` decode, Risk #1 driver parity) where the Java/JDBC env passed it — faithful tool behaviour, not a port bug. M11c-3c = demo_3 partition clean-behavior (how the data job clears a destination partition before reload across month/year/date-partitioned + non-partitioned tables × two --behavior-option flags) asserted by grepping the SQL the tool EMITS (`add_partition`/`drop_partition`/`delete`/`truncate partition`/child-table name) via a new stdout-capture `_run_capture` + `_check_message`, plus six stat-column-value format negatives and the relative/symlinked config-path dirty re-run — all live-green. **M11c-3 complete; M11d IN PROGRESS: M11d-a (`test_data_split_hdfs.sh` + `_2` — HDFS data way + data-split over HDFS + clean-action execute, live-green, harness-only) DONE; M11d-b (big_dataset over 4 migration ways + `perf_test1` COPY loader, PR #34) DONE; M11d-c (`hd_has_more_cols` HDFS tail into a widened target) DONE — M11d COMPLETE.** Remaining: M11e (python job ×4 + 2 python demos + negative + offline-mode + the per-table CSV schema-map = mechanism B). See **M11 remaining sub-tasks (planned)** below for the exact per-script list.**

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
| M4 | connection + system db | ✅ | 2026-12-09 | PR #6 (merged) |
| M5 | SQL process — config/regex rewrite engine (94 rules) | ✅ | 2026-12-08 | PR #5 |
| M6 | schema migration + DDL model | ✅ | 2026-12-09 | PR #7 + PR #9 (merged) |
| &nbsp;&nbsp;↳ M6a | DDL object model + `do_parse` + `do_native_conversion` (pure logic) | ✅ | 2026-12-09 | PR #7 |
| &nbsp;&nbsp;↳ M6b | `SchemaMigrationJob` + `SQLExecutor` primitives + online e2e | ✅ | 2026-12-09 | PR #9 (merged) |
| M7 | data migration + gpfdist/vsql/COPY/HDFS | ✅ | 2026-12-10 | PR #10/#11/#12 |
| &nbsp;&nbsp;↳ M7a | data-dependency layer (TableMeta/ColumnMeta, meta+partition probes, PerfStats, JobContext getters) | ✅ merged | 2026-12-10 | PR #10 |
| &nbsp;&nbsp;↳ M7b | core data path: `doIt` + `migrate_one_split` (select-fetch/together) + `loadTableData` (gpfdist external table + COPY FROM) | ✅ merged | 2026-12-10 | PR #11 |
| &nbsp;&nbsp;↳ M7c | select-vsql + HDFS (port-only, no local Hadoop) + offline mode | ✅ merged | 2026-12-10 | PR #12 (`800a746`) |
| &nbsp;&nbsp;↳ M7c-HDFS | HDFS dst-read gphdfs→datalake_fdw revisit + live round-trip e2e (5/5 exact) | ✅ merged | 2026-12-11 | PR #14 (`ee1e9b0`) |
| M8 | data comparison | ✅ merged | 2026-12-11 | PR #13 (`5644f55`); 257 passed + live smoke (identical→PASS, perturbed→FAIL) |
| M9 | application (python) migration | ✅ merged | 2026-12-11 | M9a PR #15 + M9b PR #16 |
| &nbsp;&nbsp;↳ M9a | python-script converter methods (`get_table_names`/`get_var_def`/`do_schema_map_conversion_on_python_stmt`/`do_python_element_conversion`/`do_python_extra_conversion`/`do_extra_drop_partition_change_conversion`) + `java_regex` mid-pattern inline-flag hoist | ✅ merged | 2026-12-11 | PR #15 (merged) |
| &nbsp;&nbsp;↳ M9b | `ApplicationPythonMigrationJob` + 6 job-facing ctx getters + full `.expect` corpus regression (12/12 modes, byte-exact) | ✅ merged | 2026-12-11 | PR #16 (284 passed) |
| M10 | entrypoint + JobType dispatch (+ committed corpus fixtures/tests) | ✅ merged | 2026-12-11 | PR #17 (merged) |
| M10.1 | import **all** Java e2e test assets (verbatim, pwd-redacted) + offline-model corpus test | ✅ merged | 2026-12-11 | PR #18 (`e9f4703`); default 301 passed |
| M11 | e2e validation vs original corpus (live DB) — all sub-milestones a–e done | ✅ DONE | 2026-12-21 | — |
| &nbsp;&nbsp;↳ M11a | e2e harness + empty_table pipeline (live-green) | ✅ | 2026-12-11 | PR #20 |
| &nbsp;&nbsp;↳ M11b | source-init (build+seed source tables) + first real-data pipeline (live-green) | ✅ | 2026-12-14 | PR #21 |
| &nbsp;&nbsp;↳ M11c-1 | pass-through model→data→compare scenarios (dist/partition/orientation/vsql/multi-period/multi-table/dup-dist/pk-uk/diff-target-name), live-green | ✅ | 2026-12-14 | PR #22 |
| &nbsp;&nbsp;↳ M11c-1b | schema-MAP remap (schema-name collapse csapdws→csapXXX; schema-map JSON xx1→yy1) model→data→compare, live-green | ✅ | 2026-12-14 | PR #23 |
| &nbsp;&nbsp;↳ M11c-2 | data-path flag variants (batch-size, separator, extra-where, data-split), live-green | ✅ | 2026-12-14 | PR #24 |
| &nbsp;&nbsp;↳ M11c-2b | model-only (drop-before-create semantics + rename, --orientation column) + target-wider-than-source, live-green (catalog-verified) | ✅ | 2026-12-14 | PR #25 |
| &nbsp;&nbsp;↳ M11c-3a | source loader for boundary/dirty tables (vsql for 0x00) + boundary pipeline, live-green | ✅ | 2026-12-16 | PR #30 |
| &nbsp;&nbsp;↳ M11c-3b | dirty 0x01 (9 pass variants) + dirty 0x00 (LATIN1 ext-enc), negative-path aware, live-green | ✅ | 2026-12-17 | this PR |
| &nbsp;&nbsp;↳ M11c-3c | demo_3 partition clean-behavior (emitted-SQL asserted) + relative/symlinked config-path dirty re-run, live-green | ✅ | 2026-12-17 | this PR |
| &nbsp;&nbsp;↳ M11d | HDFS way (data_split_hdfs/_2, big_dataset, hd_has_more_cols tail); infra already live-proven | ✅ DONE | 2026-12-21 | — |
| &nbsp;&nbsp;&nbsp;&nbsp;↳ M11d-a | `test_data_split_hdfs.sh` + `_2` — HDFS data way + data-split over HDFS + clean-action execute, live-green | ✅ DONE | 2026-12-18 | PR #33 |
| &nbsp;&nbsp;&nbsp;&nbsp;↳ M11d-b | `test_data_migration_way_big_dataset.sh` — big_dataset over 4 migration ways + perf_test1 COPY loader, live-green | ✅ DONE | 2026-12-21 | PR #34 |
| &nbsp;&nbsp;&nbsp;&nbsp;↳ M11d-c | `hd_has_more_cols` HDFS tail — HDFS way into a widened target (basic + data-split c3), live-green | ✅ DONE | 2026-12-21 | PR #35 |
| &nbsp;&nbsp;↳ M11e | python/offline/mechanism-B already covered by existing corpora; negative + demos + offline gap-fill ported | ✅ DONE | 2026-12-21 | — |
| &nbsp;&nbsp;&nbsp;&nbsp;↳ M11e-1 | `test_negative_scenario.sh` blocks A/B/C — destructive-safety (wrong stat-col / model / data negatives), catalog-asserted, live-green | ✅ DONE | 2026-12-21 | this PR |
| &nbsp;&nbsp;&nbsp;&nbsp;↳ M11e-2 | the two python demos — collate"C" on/off + model-side partition-column specify/ignore, catalog-asserted, live-green | ✅ DONE | 2026-12-21 | this PR |
| &nbsp;&nbsp;&nbsp;&nbsp;↳ M11e-3 | offline python negatives (`test_negative_scenario.sh` block D: `--include-python` existing/nonexistent) + corpus gap-fill (directory-mode) — `test_python_negative.py`, 3 tests | ✅ DONE | 2026-12-21 | this PR |
| &nbsp;&nbsp;&nbsp;&nbsp;↳ M11e-4x | `test_demo_..._python_2_4x.sh` — Enterprise 4X disaggregated variant | ⛔ N/A | 2026-12-21 | — |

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

### M4 — Connection + system db ✅ (first live-DB milestone; live smoke passed)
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
- **Acceptance (met 2026-12-09):** live smoke `tests/live_smoke_m4.py` run
  against a real **Vertica 25.3.0-8** source (`10.14.6.202:30358`, K8s CE — the
  11.x RPM was unobtainable, so the source is 25.x) and a real **SynxDB /
  Apache Cloudberry 2.5.5** target (`192.168.195.236:5432`). It drives the
  *actual* `connection.py` + `sysdb.py`: `build_connect_spec` for src/dst/meta,
  live `select version()` on both, then the full sysdb round-trip on a **postgres
  system db** — `init` (create table + version) → `add_job` (real write) →
  `query_job` (real read-back, state=inprogress) → `update_job`→success (end ts +
  execution-time populated) → date-range filter (in/out of range) → operator
  list. All checks pass; exit 0. The smoke uses a **dedicated throwaway database**
  (`v2s_meta_smoke`, created then dropped) so it never collides with user tables.
- **Bug found by the live smoke (fixed in this milestone):** `query_job` with no
  date filter emitted `job_begin_timestamp >= '0000-01-01'`, which PostgreSQL /
  Cloudberry rejects (`DatetimeFieldOverflow`, no year zero). The 98 sqlite unit
  tests could not catch it — sqlite compares timestamps as plain strings, so the
  sentinel parsed fine there but fails on the real wire protocol. Fix: when no
  date is given, **skip** the date predicates entirely (dialect-portable, keeps
  the "match all" intent) instead of emitting the Java `0000-01-01`/`9999-01-01`
  sentinels. This is exactly the class of bug the "live smoke required" rule exists
  to catch.
- **Operational caveat surfaced (not a code bug):** the system-db table is named
  `jobs` unqualified. Pointing the metadb at a *shared* database that already has
  a user table called `jobs` (the target `gpadmin` db here had an unrelated 50k-row
  HR sample `jobs` table) makes `create table if not exists` a silent no-op and the
  insert hit the wrong table. The system db is meant to be a dedicated database/
  schema (the Java original used a separate H2/opengauss instance); the live smoke
  therefore isolates it. Worth a dedicated-schema note in M10 wiring/docs.
- **Done:** 2026-12-09. (See Risk register #1–#3.)

### M5 — SQL process: config/regex rewrite engine ✅ (core risk)
- **Goal:** the config-driven SQL rewrite engine (the "regex rules"), built on
  `java_regex`, with **no** live-DB and **no** DDL-model dependency.
- **Java sources:** `sqlprocess/{SQLConverter(1941), SQLScriptReader}`.
- **Scope boundary (decided here):** `SQLConverter` mixes three concerns; only
  the pure rule engine is M5. Deferred on purpose:
  - `doParse` / `doNativeConversion` (need the `migrate.schema.ddl.*` model) → **M6**.
  - `doPython*` / `doExtraDropPartition*` (application-python migration) → **M9**.
  - `getTableNames` / `getVarDef` (table-name *extraction*, consumed by data
    migration) → **M7** (kept out to keep the rewrite engine cohesive).
  - `SQLExecutor` is DB-execution glue (live connection + `TableMeta`/`ColumnMeta`)
    → **M6/M7**, not a "regex" unit.
- **Delivered:** `sqlprocess/{__init__,converter,script_reader}.py`.
  `converter.py` ports: `do_function_conversion` (+ `_find_and_process_way2`,
  datatype-aware column check), `do_datatype_conversion`,
  `do_datatype_conversion_v2` (collate-C group, gated by `do_add_collate_c`),
  `do_schema_map_conversion(_one_stmt)` (schema-map array + schema-map-to-account),
  `do_table_map_conversion(_one_stmt)`, `do_null_processing`.
- **Rule-count correction (honesty):** the plan said "135 rules". The real
  production general-config (`config/v2h.json`) has **94**: 85 `sql-function` +
  2 `datatype-map` + 5 `datatype-map-v2` (nested) + 2 `schema-map`. ("135" was an
  over-estimate; the `java_regex` M1 docstring still says "~135" and is left as-is.)
- **Fidelity preserved (ported quirks, documented in `converter.py`):**
  per-path case sensitivity (most `replaceAll` are case-sensitive; `(?i)` is
  opt-in; `findAndProcess_way2` is CI throughout); `matched` uses whole-string
  `String.matches` (gates only logging + the V2 `once` break); `doNullProcessing`
  finds case-insensitively but rewrites with a case-sensitive `replaceFirst`.
- **Tests:** 19, driven by rule fixtures copied verbatim from `config/v2h.json`
  (so they double as a regression corpus), asserting exact transforms including
  the two null-processing case quirks. Suite **102 passed**.
- **Acceptance:** met for the rule engine. Broader `.expect`-corpus regression
  (whole-file conversion) depends on the DDL path (M6) and is revisited in M11.

### M6 — Schema migration + DDL model ✅ (M6a + M6b done; live e2e passed)
- **Java sources:** `migrate/schema/**` — `SchemaMigrationJob`, `meta/*`,
  `ddl/*` (CreateTableDDL 570, etc.); plus `SQLConverter.doParse` /
  `doNativeConversion` and `SQLExecutor` (deferred from M5).
- **M6a ✅ (pure logic, no live DB):** 9 `DDLObj` subclasses (`convert()` the one
  render contract) + `SQLConverter.do_parse` dispatch + `do_native_conversion`
  (3 rounds: parse → CommentColumn name fixes + distribution-key injection →
  convert). Deliberate deviations from Java, all tested: a V25 `default_namespace.`
  pre-pass that normalizes three/four-part names to two-part (auto-detected, so
  pre-V25 dumps are untouched); drop inline `PRIMARY KEY ... DISABLED`; keep
  `DISTRIBUTED BY` (SynxDB 4.5 `version()` is not Enterprise → not v4x); and a
  **deterministic** distribution-key rule (prefer the SEGMENTED `_super`
  projection, else the first SEGMENTED; an UNSEGMENTED projection never nulls a
  found key) replacing the Java traversal-order dependence. Tests: `tests/
  test_ddl_objects.py` (19), `tests/test_create_table_ddl.py` (11),
  `tests/test_native_conversion.py` (12) against the real V25 EXPORT_OBJECTS
  fixture `tests/fixtures/vertica_export/rep_schema_v25.sql`.
- **M6b ✅ (live DB):** `sqlprocess/executor.py` = `SQLExecutor` execute-only
  primitives (`execute` / `execute_new` / `execute_others` / `execute_sqls` /
  `get_row_count`; `getTableMeta` / `isPartitionTable` / `findLastN*` stay in M7).
  `migrate/schema/schema_migration_job.py` = `SchemaMigrationJob` (extract →
  convert → execute; online + offline). Config-layer work also done: the
  Vertica→SynxDB datatype map (`config/vertica25_datatype_map.json`) with target
  types **verified against live SynxDB 4.5** (long varchar→text, (long) varbinary→
  bytea, geometry(N)/geography(N)→geometry/geography (strip the Vertica modifier;
  PostGIS present), and int→bigint; uuid/interval/timestamptz/bytea native), plus
  a `partition_rule` for the partitioned representative table. Deliberate deviation:
  `execute_sqls` skips blank/comment-only blocks (a real driver raises on them;
  Java relied on the file round-trip not producing one). Tests: `test_executor.py`
  (9, vs in-memory sqlite), `test_schema_migration_job.py` (5, offline + online
  wiring with fake connections).
- **Acceptance met:** Vertica DDL → SynxDB DDL output matches the Java tool on the
  schema test scripts (M6a: unit); **live V25→SynxDB build passed** (M6b e2e,
  `tests/live_smoke_m6b.py`, 2026-12-09): the whole `v2s_m6` schema migrated online
  — 3 tables + 4 list-partition children created, distribution keys match the
  SEGMENTED super projections, rep_sales list-partitioned, every proprietary type
  mapped, table/column comments preserved.

### M7 — Data migration 🔵 (largest module; split M7a/M7b/M7c)
- **Java sources:** `migrate/data/DataMigrationJob` (2140), `perf/{PerfStats,PerfStatsHdfs}`,
  `migrate/schema/meta/{TableMeta,ColumnMeta}`, and the `SQLExecutor` metadata/partition
  helpers. (Correction to the earlier note: `SQLConverter.getTableNames` / `getVarDef`
  are **not** DataMigrationJob dependencies — their only caller is
  `ApplicationPythonMigrationJob`, so they move to **M9**, not M7.)
- **Scope split** (HDFS is port-only — this box has no Hadoop; see M7c):
  - **M7a — data-dependency layer ✅ (2026-12-10, `feat/m7a-data-deps`).** Ported
    `TableMeta`/`ColumnMeta` (migrate/schema/meta), `PerfStats`/`PerfStatsHdfs`
    (perf), and the `SQLExecutor` helpers the data path needs: `get_table_meta`
    (reads source column metadata from DB-API `cursor.description`),
    `get_escape_col_query_str` (string-column backslash/newline escaping, exact Java
    SQL text), `is_partition_table` / `get_partition_column_name` (target partition
    probes). Added the five JobContext getters these consume (`is_v4x`,
    `is_do_replace_0x00/01`, `get_replace_0x00to/01to`); the rest of the
    data-migration fields were already loaded in M3b and get their getters in M7b
    alongside the logic that uses them.
    - **Type classification:** Java classified columns with `java.sql.Types` ints;
      DB-API gives only the driver `type_code`. For the source Vertica that is the
      catalog type OID — verified live on the 25.3 cluster (char/varchar/long varchar
      = OID 8/9/115 → string; int/float/numeric = 6/7/16 → number; the rest neither).
    - **Deliberate deviation from Java `isV4X()` for the partition catalog:** Java
      picked the partition query with `ctx.isV4X()` (version string contains
      "Cloudberry" AND "Enterprise"). That heuristic was written for the
      *Enterprise* and is wrong for Apache Cloudberry 2.5.5 / SynxDB 4.5 (version is
      "Cloudberry" but not "Enterprise", so isV4X=False) — which uses PG14-native
      partitioning and has **removed** `pg_partition`; the legacy query errors there
      (confirmed live). So `is_partition_table`/`get_partition_column_name` now
      **probe** `_target_uses_legacy_partition_catalog` (is `pg_partition` present?)
      instead of reading `is_v4x`: present → legacy GP path, absent → native
      (`relkind='p'` / `pg_partitioned_table`). This fixes Java's behaviour on the
      target without touching the DDL use of `v4x` (there `v4x=False` correctly keeps
      `DISTRIBUTED BY (key)` — a live-verified choice in M6b — whereas the partition
      catalog needs the native path; the single Java flag could not serve both).
    - **Tests:** unit **+40** (table_meta 19, executor_meta 13, perf_stats 8), suite
      **212 passed**; acceptance oracle `tests/live_smoke_m7a.py` passed against live
      V25 (get_table_meta + OID classification) and live SynxDB 4.5 (native partition
      probes, `pg_partition` confirmed absent).
  - **M7b — core data path ✅ (2026-12-10, `feat/m7b-data-core`).** `DataMigrationJob.do_it`
    (online; multi-table, stat-column, data-split thread pool → `concurrent.futures`) +
    `migrate_one_split` select-fetch/together branch (streaming read via `fetchone`, batch
    write, per-char escape + 0x00/0x01 replace) + `load_table_data` with the gpfdist
    external-table path **and** the `COPY FROM` path (psycopg2 `copy_expert`) +
    `clean_before_load_table_data` / `adjust_separator` / `do_workaround` /
    `write_data_migration_final_result_message` / `start_gpf_dists`. select-fetch vs
    select-together collapse to one streaming loop (vertica_python always streams).
    **Live e2e passed — BOTH load paths** (V25 → SynxDB 4.5, tool runs on the SynxDB
    coordinator host so gpfdist call-back works): (1) **COPY FROM** — 7-row boundary
    table (backslash, embedded newline, literal `\N`/`\.`, NULL, numeric), every value
    round-trips; (2) **gpfdist external table** — benign 5-row table (CSV can't unescape
    backslash/newline, so Phase 2 is benign), start gpfdist → CREATE EXTERNAL TABLE
    `gpfdist://…` → INSERT…SELECT → post-insert row-count check → drop, row count exact
    incl. NULL. Both exercise the multi-batch loop (read_row_count=2, load_batch_count=2).
    (The non-separate-gpfdist location URL is `gpfdist://IP:PORT///*` — faithful to Java,
    triple slash tolerated by gpfdist.) 17 new unit tests
    (escape, batch-loop wiring, COPY SQL text, clean modes, adjust-separator, gpfdist
    start, M7c boundaries fail loudly). Suite 229 passed.
  - **M7c — remaining paths ✅ (2026-12-10, `feat/m7c-data-remaining`).** `select-vsql`
    read path (migrate_one_split runs the `vsql` CLI as a subprocess that writes one
    file; escaping is done IN SQL via `get_escape_col_query_str`, not in Python; NULL via
    `-P null='\N'`; license-only stderr tolerated) → load via COPY FROM/gpfdist. HDFS
    `EXPORT TO PARQUET` on src + PARQUET external table on dst (no gpfdist started
    for this way) + `generate_hdfs_data_delete_cmd`. Originally landed gphdfs port-only;
    **the dst read was moved to `datalake_fdw` and live round-trip e2e verified 2026-12-11**
    (`feat/m7c-hdfs-datalake-fdw` — see risk register #5 for the full diagnosis + 4 fixes).
    **Mechanism note:** the two halves use different transports — src write-out is Vertica
    `EXPORT TO PARQUET` over **webhdfs (HTTP)**, dst read-in is SynxDB via a
    **`datalake_fdw` foreign table** over HDFS RPC (Cloudberry 2.5.5 / SynxDB 4.x has no
    gphdfs). Offline mode in `do_it` (single table; count local
    file lines; clean; load pre-exported files; multi-table rejected). context +8 getters
    (hdfs_*, source_user/source_pwd). 6 new wiring tests replaced the 3 "not implemented"
    stubs; suite **232 passed**. **vsql path live-tested V25→SynxDB 4.5** (`live_smoke_m7c.py`):
    boundary data (backslash, newline, literal `\N`/`\.`, NULL, numeric) round-trips via
    SQL-side escaping + COPY FROM. **Deliberate deviation:** Java hardcodes vsql's `-C`
    (connection load balancing); made it a ctx flag `vsql_load_balance` (default True = Java).
    This box reaches V25 via a K8s LB and `-C` redirects vsql to an unreachable backend (SSL
    negotiation timeout) while the Python driver connects fine; the live run first failed
    LOUD here (correct), then passed with `-C` off. hdfs stays port-only.
- **Acceptance:** each ported load path runs against live DBs (HDFS excepted); row
  counts match; parallel-split behaviour matches Java.

### M8 — Data comparison ✅ (code-complete + live-verified)
- **Java sources:** `migrate/compare/DataComparisonJob` (+ the compare-only
  `SQLExecutor` helpers `findLastNotNullStrNumColumn` / `findLastNStrNumColumn` /
  `is{Number,String}ClassType`, which were deferred from M7a to here).
- **Done (2026-12-11):**
  - `migrate/compare/data_comparison_job.py` — `DataComparisonJob.do_it` dispatches
    `--compare-type` (`count` / `specificColumn` / `lastNotNullStrNumColumn` /
    `lastNStrNumColumn`) to one engine `_compare_specific_column`, which builds a
    single aggregate query per side (`count`/`sum`/`avg`, `length()` wrapping for
    string columns under sum/avg), applies stat-column / partition-child-table /
    extra-where logic, reads the one-row result on each side and compares with
    `data_utility.compare_value` (M1). Result = AND of every per-table/per-value
    compare; a per-table error is caught → FAIL and the run continues (faithful).
  - `sqlprocess/executor.py` — added the four compare helpers.
  - `context.py` — added getters `get_compare_type/column/algorithm/scale/last_n`,
    `is_do_total_row_count_if_count_one_column`, `get_dest_host/port/db_name`.
- **Deliberate deviations (documented in code):**
  1. **`find_last_not_null_str_num_column` — Java bug FIXED (user-approved 2026-12-11).**
     Despite its name the Java loop overwrites while walking back-to-front, so it
     returned the *first* qualifying column, not the last; its sibling
     `find_last_n_str_num_column` does it correctly, so the two were inconsistent (an
     accidental bug). A **live probe proved the impact**: in `compare-type
     lastNotNullStrNumColumn`, a diff in the real last column was *silently missed*
     (false PASS). Fixed by `break`-ing on the first match from the end. Re-verified
     live: the same probe now returns FAIL (catches the diff). Test updated
     (`test_find_last_not_null_returns_true_last_qualifier`).
  2. **`_format_summary` helper** — Java `String.format("", args)` silently ignores
     extra args; Python `"" % args` raises. Since an error can fire before the
     message template is assigned, summaries are built via a `%s`-count-aware helper
     so the per-table error handler never crashes (matches Java's lenient behaviour).
  3. SQL NULL (JDBC `getString`→null) → Python `None`; a NULL in a compared value
     surfaces as a caught error → FAIL (not a silent pass), as in Java.
- **Tests:** `tests/test_executor_compare.py` (9) + `tests/test_data_comparison_job.py`
  (14) + 2 context getters = **25 new; suite 257 passed**. Wiring-level: dispatch,
  AND-of-results, exact aggregate SQL text, stat-column WHERE + child partition name,
  extra-where merge, auto-pick columns, per-table error → FAIL.
- **Live smoke PASSED (2026-12-11)** — `tests/live_smoke_m8.py` (env-cred'd, not
  pytest-collected), source Vertica 25.3 (`10.14.6.202:30358`) vs target SynxDB 4.5
  (`192.168.195.236`). Builds schema `v2s_m8` table `t_cmp` with identical data on
  both ends, then: (1) identical → `do_it` True — which required `count(*)`,
  `sum(id)` AND `sum(length(v))` (the string branch) to all match across the two
  engines; (2) delete one target row → `do_it` False — the engine detected the diff.
  The live partition probes also ran (plain table → "not partitioned", native path).
  Integer-valued aggregates were chosen so they round-trip without the numeric-dot
  edge of `compare_value` (a faithful property, not something the smoke needs to probe).
- **M10 note:** no central job dispatcher exists yet; wire
  `JobType.DATA_COMPARISON_JOB → DataComparisonJob` (and the other jobs) at M10.

### M9 — Application (python) migration 🔵 (split M9a / M9b)
- **Java sources:** `migrate/application/python/ApplicationPythonMigrationJob`
  (job) + the python-specific `SQLConverter` methods.
- **Acceptance:** embedded-SQL rewrite of customer scripts matches the
  `.expect` corpus under `python_script/`.

#### M9a — python-script converter methods ✅ (code-complete)
- **Ported into `sqlprocess/converter.py`:** `get_table_names`, `get_var_def`,
  `do_schema_map_conversion_on_python_stmt` (+ `..._one_stmt_on_python_stmt`),
  `do_python_element_conversion`, `do_python_extra_conversion`,
  `do_extra_drop_partition_change_conversion`. Faithful to Java, quirks included
  (e.g. `_java_split` reproduces `String.split(sep,0)` trailing-empty drop; the
  Java whitespace classes are preserved; the per-file `all_*_table_names` sink is
  the existing M7a one, which produces the clean `.tablename.list` names).
- **`java_regex` hardening (necessary for M9):** the `DSN-name` config patterns
  use a mid-pattern global inline flag (`'(?i)Vertica…'`). Java allows it anywhere;
  CPython only tolerates it at position 0 and **raises `re.error` from 3.11 on**.
  Since `pyproject.toml` declares `requires-python >=3.8`, this was a latent crash
  on a supported interpreter, so `java_regex` now hoists any global inline flag
  group into the `flags` argument (scoped `(?i:…)`, lookarounds, named groups are
  left untouched). Verified on 3.9; the hoist makes 3.11/3.12 correct too.
- **Tests:** `tests/test_python_converters.py` (unit, intent-asserting) +
  `tests/test_java_regex.py::test_mid_pattern_global_inline_flag_is_hoisted`.
  Full suite **275 passed**.
- **Not yet proven at M9a:** these are unit-level. The full-file fidelity (SQL
  block extraction + the exact `.expect` bytes, incl. schema-map on/off, tablename,
  manual-work, change-drop-partition, no-collateC, subdirs, 2-DSN) is **M9b**.

#### M9b — ApplicationPythonMigrationJob + corpus regression ✅ (corpus-verified)
- **Ported:** `ApplicationPythonMigrationJob` →
  `migrate/application/python/application_python_migration_job.py` (the `doIt`
  driver + `extractSQLThenConvert_generalWay`, the `'''…'''` block scanner), plus
  the 6 thin job-facing ctx getters (`get_manual_python_dir`/`get_include_python`/
  `get_python_lib_file_path`/`get_create_link_to_python_lib_file_path`/
  `get_do_schema_map_of_script`/`get_job_sub_type`).
- **Two faithful-port gaps the corpus exposed and this PR fixes** (both were
  latent before M9b):
  1. `CreateTableDDL.parse` / `CreateTemporaryTableDDL.parse` did **not** call
     `ctx.add_one_create_table_stmt(stmt)` (the M6a port left a TODO). Without it
     `doFunctionConversion`'s check-column-datatype cast rewrite can't find a
     column's declared type, so `0::bigint` casts silently fell back to
     `0::varchar`. Added, matching Java (CreateTableDDL.java:102 / :93).
  2. `do_null_processing` used Python `str.split("\n")` (keeps the trailing empty)
     then re-added `"\n"`, doubling a trailing newline → a spurious blank line in
     the output. Fixed to use `_java_split` (Java `split(sep,0)` drops the trailing
     empty).
- **Acceptance — DONE.** Ran the job locally against the on-box Java fixtures +
  real customer config (`v2h-current.json` + the 3694-entry `模型归属…csv`), per
  the Java e2e scripts. **12/12 scenarios byte-exact** vs the `.expect` corpus:
  schema / no-schema-table-mapping / without-getConnection / 2-DSN / with-getConnection
  / subdir / subsubdir / sp_plain / no-collateC / change-drop-partition / tablename /
  manual. That corpus + config are customer-sensitive and are **not** committed to
  this public repo; committed tests are `tests/test_python_job.py` (synthetic,
  CI-runnable) + the M9a converter units. Full suite **284 passed**.
- **M10 wiring note:** the job needs `ctx.verify_and_save_schema_name_map()` to be
  called once after config load (the Java entrypoint, ~line 283); it is not yet
  wired into `cli.process` — do it at M10 (the central dispatcher), alongside
  `JobType.APPLICATION_PYTHON_MIGRATION_JOB → ApplicationPythonMigrationJob`.

### M10 — Entrypoint + JobType dispatch 🔵
Scoped (user, 2026-12-11) to **entrypoint + dispatch only**; the three unported
jobs (testdata/query/transfer) are deferred and wired as loud stubs, to be
ported on demand.
- **Java source:** the Java entrypoint class (main + `doIt` + `checkVersion`).
- **Ported:** `src/vertica2synxdb/__main__.py` — `main` (job-id, `cli.process`,
  logging init, job-id-file, `sysdb.init`, exit code), `run` (= `doIt`, the
  `if task_has_job(...)` chain), `check_version`. The console entry
  `vertica2synxdb = "vertica2synxdb.__main__:main"` (already declared in
  `pyproject.toml`) now resolves.
- **Wired jobs:** `SCHEMA_MIGRATION_JOB`→`SchemaMigrationJob`;
  `DATA_MIGRATION_JOB`→`DataMigrationJob` (+ an automatic `DataComparisonJob`
  pass, as in Java); `DATA_COMPARISON_JOB`→`DataComparisonJob`;
  `APPLICATION_PYTHON_MIGRATION_JOB`→`ApplicationPythonMigrationJob`, **preceded
  by `ctx.verify_and_save_schema_name_map()`** (Java entrypoint, ~line 283)
  — the schema-table map load that no production path invoked before M10.
- **Deferred (loud stubs):** `TESTDATA_JOB` / `QUERY_JOB` / `TRANSFER_JOB`
  dispatch branches are present in the correct order but raise
  `NotImplementedError`, so a task asking for one fails loudly, not silently.
- **Committed real corpus (policy change, user 2026-12-11: the old customer
  corpus is no longer sensitive):** the real scripts + 3694-row schema-table
  CSVs + rules + `.expect` are now committed under
  `tests/fixtures/python_corpus/`. Only the DB passwords are redacted — in
  `config/v2h-1.0.0.json` the `dest-pwd`/`source-pwd`/`metadb-pwd` values are
  `REDACTED` and `password-encrypted` is `false` (the python job is offline and
  never connects, so the values are unused).
- **Tests:**
  - `tests/test_entrypoint.py` — 10 wiring tests: each JobType branch reaches the
    right job; the python branch loads the schema map *before* the job; multi
    job-type order; deferred jobs raise; `check_version` skips the DB for python;
    `main` maps failure to exit 1.
  - `tests/test_python_corpus.py` — the full byte-exact corpus regression over all
    12 modes, run against the committed fixtures. **Opt-in** (`V2H_CORPUS=1`)
    because the 3694-row map makes the heavier scripts take tens of seconds each;
    the default unit run skips it (12 skipped) and stays < 1s.
- **Acceptance:** `entry.main` runs the python task end-to-end (verified: the
  real main drives schema/with_getconn/sp_plain to `result [PASS]`); the committed
  corpus reproduces all 12 `.expect` byte-exact; default suite green.
- **M11 note:** `checkVersion` and the schema/data/compare branches touch live
  DBs — exercised for real only at M11 (live Vertica + SynxDB).

### M10.1 — Import all Java e2e test assets 🔵
Per user (2026-12-11): the whole Java test suite + data is no longer sensitive —
bring **every** test case and fixture in, one not missed (DB passwords still
redacted, a security not a sensitivity matter).
- **Committed:** `tests/fixtures/java_e2e/` — a verbatim mirror of
  `command_line_tool/{end_to_end_test,config}` (the Java `tmp/`+`log/` run output
  excluded as generated artifacts). All `dest`/`source`/`metadb-pwd` in the two
  config JSONs are `REDACTED`, `password-encrypted=false` (the offline
  conversions never connect). See `tests/fixtures/java_e2e/README.md`.
- **New committed test now runnable offline:** `tests/test_offline_model_corpus.py`
  — `--job-type model --mode offline` over `input-model-offline/tt.sql`, all 7
  option variants (default / dist-column / partition-column / no-partition-column
  / DISTRIBUTED_REPLICATED / DISTRIBUTED_RANDOMLY / no-schema-map), byte-exact,
  in the **default** suite (model conversion doesn't apply the 3694-row map, so
  it's fast).
- **Known gap (surfaced here, fix later):** the entrypoint does not yet create
  the input/output *model* dirs (Java does this in `LogUtility.init`); the
  offline-model test pre-creates the output dir. Wire the folder creation into
  `__main__`/logging when the model path is exercised for real.

### M11 — E2E validation vs original corpus (live DB) 🔵 (M11a done)
- **Java sources:** the `testenv_init_script/*.sql` + online `*.sh` + the
  `output-data-online/**` / `output-model-online/**` `.expect`, now archived under
  `tests/fixtures/java_e2e/`.
- **Acceptance:** key scenarios produce output consistent with the Java tool on
  a live Vertica + SynxDB environment. (Note: this is *consistent*, not blind
  byte-exact — the Java online corpus was produced against the Enterprise
  disaggregated target; the `_4x` scenario variants are N/A for our MPP target.)

#### M11a — e2e harness + first live pipeline ✅ (2026-12-11)
- **`tests/e2e_m11.py`** — a Python driver replacing the Java shell harness
  (`bin/run.sh` + `run_e2e_test.sh` + `test_scenario_scripts/*.sh`). Each Java
  `run.sh --job-type …` becomes one in-process `run_tool()` call; a scenario is a
  sequence of them with exit-code checks, exactly like the shell `if [ $? != 0 ]`.
  - **In-process, not subprocess:** reproduces `__main__.main`, injecting the
    passwords into the context *after* `cli.process` parses the config (there is
    no `--source-pwd`/`--dest-pwd` CLI option, and `cli.process` opens no DB
    connection). The generated config carries a **blank** password, so **no
    secret is written to disk** — important since this repo is PUBLIC.
  - **Nothing hard-coded about the env:** every connection field (host/port/user/
    db/password) comes from environment variables, like `tests/live_smoke_*.py`.
  - Config generated into a scratch dir from the Java `v2h-current.json`.
- **`test_empty_table` scenario (model → data → compare) is LIVE-GREEN** against
  source Vertica 25.3 + target Cloudberry 2.5.5 (incl. the auto-compare
  Java runs after a data job). Target DDL verified correct for MPP:
  `PARTITION BY LIST(statis_date)` (native PG14) + hash `DISTRIBUTED BY(statis_date)`.
- **3 MPP-vs-Enterprise differences handled in the harness-generated config**
  (not product code): (1) `tablespace-name-optional=true` — the MPP target has no
  tablespace, while the Java default `false` forces a `tablespace-name` on model/
  python jobs (cli.py:559-564, built for the Enterprise disaggregated target);
  (2) strip `dest-properties`'s `preferQueryMode=simple` — an opengauss JDBC
  property that `connection.py` turns into the libpq option `-c preferQueryMode=
  simple`, which Cloudberry/PG14 rejects ("unrecognized configuration parameter");
  (3) schema pass-through (`do-schema-map-in-script=false`).
- **1 real port bug fixed in product code** — `migrate/compare/data_comparison_job.py`
  `_read_compare_row_value`: an empty table's `sum(length(col))` is SQL NULL on both
  sides; the old `str + None` crashed and wrongly reported FAIL. Java `getString`
  returns `null` and `String + null` yields the literal `"null"`, so both sides
  join to the identical `"0,…,null,…"` and the compare PASSES. Fixed to emit
  `"null"` for a NULL (verified against Java `DataComparisonJob.java:341-345`).
  Regression covered by 5 new unit tests. **Full suite: 306 passed, 12 skipped.**
- **Deferred to later M11 sub-tasks:** M11b (done — see below), M11c (the ~20
  non-HDFS model/data/compare scenarios + `.expect` alignment), M11d (HDFS/
  datalake_fdw scenarios), M11e (negative + python-online + wrap-up).

#### M11b — source-init + first real-data pipeline ✅ (2026-12-14)
- **`tests/e2e_init_source.py`** — the missing source-build step. The Java harness
  never *built* its source tables (`test-init-drop-create-db.sh` only drops/creates
  the **target** db + loads the target UDF pack); the `testenv_init_script/*.sql`
  source DDL+seed was applied to Vertica by hand. This runner applies the source
  clean-set to live Vertica: env-driven (`V2S_SRC_*`), idempotent (drop+create),
  with a semicolon splitter that respects single-quoted strings. Ensures the
  `csapdws`/`csaprp`/`xx1`/`yy1` schemas (the two csaprp `.create_table.sql` files
  don't self-create `csaprp`) and pre-drops the `select-into` derived table
  `tb_dws_ct_vona_commu_day_2` (not self-dropping) so re-runs stay clean. Post-load
  verify: anchor seeded (500 rows), `t_pk`/`t_uk` 9 each, etc. **Fixtures untouched**
  (verbatim Java mirror) — all adaptation lives in the runner.
  - **Deferred clean-up set** (needs a `COPY`/dirty-byte loader, built when the
    scenario using it is ported): `perf_test1` + `boundrary_data[_2]` (Vertica
    `COPY` blocks), `tb_dirty_data` (0x01) and `tb_dirty_data_2.has0x00` (raw
    0x00/0x01). `db_init*.sql` is **target-side** and hand-maintained — never ported.
- **Target precondition is the user's UDF pack, verified live, not assumed.** The
  "direction 1" decision: the target db `db1test_synxdb` is non-destructive — we
  never drop/recreate it. Probed `db1test_synxdb`@192.168.195.236 (Cloudberry
  2.5.5): `add_partition`/`drop_partition`/`purge_table`/`nvl`(×14)/`nvl2`/
  `regexp_like` present, `pg_partitions` **view** present, `search_path` includes
  `public` so the migrated unqualified `add_partition(...)` resolves. This closes
  the M11a "known risk" (GP-legacy partition helpers): the user re-implemented the
  whole 4X-compat UDF pack on the target (Feishu doc), so it is a satisfied
  precondition, not a porting task.
- **`test_commu_day` scenario (model → data → compare) is LIVE-GREEN** on a
  REAL-DATA partitioned table (`csapdws.tb_dws_ct_vona_commu_day`, 5 partitions ×
  100 rows; migrates the `statis_date=20230920` partition). gpfdist load: read 100
  / write 100; compare: count + last-3-string/number `sum(length)` all match. This
  exercises a non-trivial compare on real rows, which empty_table could not.
- **2 real port bugs fixed in product code** (both the Java-`null`-stringifies
  class; neither reachable with an empty table, so both first surfaced on real data):
  1. `context.py get_input_folder_data_hdfs()` — on a **non-HDFS** run
     `hdfs_folder_root` is `None`; Java builds a harmless `"null/…"` path there
     (only used by the HDFS way), Python's `None + str` crashed the whole data job.
     Fixed to mirror Java: a `None` operand stringifies to `"null"`.
  2. `__main__.py` — the entrypoint never created the model/data/python/testdata/
     **gpfdist** IO folders that Java `LogUtility.init` creates (the long-standing
     M10.1 gap; the Python `log_utility.init` deliberately dropped them as "the
     orchestration layer's concern" but nothing re-added them). gpfdist refuses to
     start when its `-l` log dir is missing → the data job failed with "FAIL, start
     gpfdist". Ported the folder-creation faithfully into a new
     `__main__.init_io_folders(ctx)` (same list as Java, same two entries commented
     out), called right after `log_utility.init`. **This closes the M10.1 gap.**
- **Harness** (`tests/e2e_m11.py`): prepend the gpfdist bin dir to `PATH`
  (`/usr/local/synxdb4/bin`, overridable via `V2S_GPFDIST_BIN_DIR`) exactly like
  `live_smoke_m7b.py` — gpfdist is invoked by bare name and isn't on PATH; and call
  `entry.init_io_folders(ctx)` instead of the old ad-hoc `makedirs` workaround. The
  tool runs ON the SynxDB coordinator (192.168.195.236), so the target segments can
  fetch over HTTP from this host's gpfdist.
- **Full suite: 306 passed, 12 skipped** (no regression from the context/entrypoint
  changes); live: `empty_table` + `commu_day` both PASS.
- **Known risk still open (unchanged):** `db_init.sql`'s GP-legacy helpers were the
  M11a risk — now resolved on the target by the user's UDF pack (above). Remaining
  M11c/M11d work still needs the COPY/dirty-byte source loader.

#### M11c-1 — pass-through model→data→compare scenarios ✅ (2026-12-14)
- **Scope: the "decision A" pass-through slice of M11c** — target schema = source
  schema, `do-schema-map-in-script=false`; the schema-MAP feature (`csapdws`→mapped
  warehouse) is **deferred to M11c-1b**. These are the non-HDFS `model`/`data`/
  `compare` scenario scripts whose only variation is CLI flags, run live against the
  SynxDB4 target. All 8 sub-scenarios **live-green** (`tests/e2e_m11.py c1`), full
  unit suite **306 passed / 12 skipped**:
  - `pipeline` — 4 distribution/partition variants (default, `--no-partition`,
    `--table-distribution-column DISTRIBUTED_REPLICATED`, `…_RANDOMLY`);
  - `pipeline_orientation` — `--orientation column` variants;
  - `pipeline_vsql` — the `select-vsql` data way (**surfaced the HEADER bug below**);
  - `multiple_period` — multi `--stat-column-value` periods;
  - `multi_table` — anchor + `tb_dws_ct_vona_commu_day_2`, `--compare-lastN 5`;
  - `dup_dist_col` — duplicate distribution column (0-row table);
  - `pk_uk` — loop `t_pk`/`t_uk`, delete+reload with target-count asserts (0 then 9),
    `--try-get-data-anyway`;
  - `diff_target_table_name` — `--target-table`, target-count asserts (0 then 100).
- **1 real port bug fixed (`_load_with_gpfdist` HEADER guard).** Java's gpfdist load
  path forces `headerClause=""` **and** `setColumnValueHeader(false)` for
  `select-vsql` (vsql writes tuples-only `-At`, so its file has **no** header row);
  the Python port kept this guard in `_load_with_copy_from` but **dropped it in
  `_load_with_gpfdist`**. Result: the external table was created with `HEADER`, which
  skips the first **data** row → a vsql load of N rows loaded N-1 (100→99), and the
  post-load row-count check correctly failed. Restored the guard (faithful to Java).
  Not reachable before M11c because no earlier live test exercised the vsql+gpfdist
  combination on non-empty data.
- **1 test-env accommodation (not a port bug): vsql benign-stderr tolerance.** The
  single-node CE **source** (k=0) emits a benign `WARNING 6046 … 0-safe` on every
  connect; vsql prints it to stderr and the start-detection (Java-faithful: tolerates
  only a `license` line) called it a failure. Added a ctx knob
  `vsql_benign_stderr_markers` (**default empty = exact Java behaviour**); the harness
  sets it to tolerate `0-safe` (override via `V2S_VSQL_BENIGN_STDERR`). Same pattern
  as the M7c `vsql_load_balance` knob: product default unchanged, test env opts in.
- **Harness (`tests/e2e_m11.py`): M11c-0 additions** — `_env_bool`/`_dst_conn`
  (psycopg2 from `V2S_DST_*`)/`assert_target_count` helpers; inject
  `vsql_load_balance=false` (this box's K8s-LB source) and the benign-stderr markers.
- **source-init idempotency fix:** the two `csaprp.*.create_table.sql` files carry no
  `drop table if exists` (unlike the csapdws ones), so re-runs hit "already exists".
  Added them to the runner's `PRE_DROP` list (fixtures still untouched).

#### M11c-1b — schema-MAP remap (model/data/compare target-schema) ✅ (2026-12-14)
- **The schema dimension c-1 deferred.** Research clarified there are **two
  independent "schema map" mechanisms** (verified against the Java source):
  - **Mechanism A** — `schema-name` (`schema_map_to_account`, a single-account
    collapse of *every* source schema) **or**, when `schema-name` is empty, the root
    `v2h.json` `schema-map` JSON list (per-schema `from→to`). This is the one that
    actually moves the **model/data/compare** target table to a different schema
    (`converter.do_schema_map_conversion*`, consumed in the schema/data/compare jobs).
  - **Mechanism B** — the per-table CSV map (`schema-table-name-map-config-file`) gated
    by `do-schema-map-in-script`, which rewrites `schema.table` refs **only inside the
    python job's** migrated scripts. **It does not touch model/data/compare.** (So the
    M11 "pass-through = `do-schema-map-in-script=false`" note was about the python job;
    model/data/compare pass-through is really "`schema-name` empty + no `schema-map`".)
  - M11c-1b covers **mechanism A** (model/data/compare); mechanism B rides with the
    python-job milestone (**M11e**).
- **Harness:** `build_config` now defines **three** target warehouses off one shared
  dest-conn block — `self_test_target` (pass-through, unchanged for c-1),
  `self_test_target_schema_name` (`schema-name=csapXXX`), and
  `self_test_target_no_schema_map_to_account` (`schema-name=""` → falls back to the
  root `schema-map` JSON `xx1.→yy1.`). The `schema-map` JSON survives in the copied
  `v2h.json` (only `dest-properties` is stripped), so no extra fixture is needed.
- **2 sub-scenarios, both LIVE-GREEN** (`e2e_m11.py c1b`), model→data→compare each
  asserting the table lands in the **remapped** schema (not the source schema):
  - `schema_name_map` — real-data anchor `csapdws.tb_dws_ct_vona_commu_day`
    (100 rows @ 20230920) → **csapXXX** (folds to `csapxxx` on the target); target
    count 0 after model, 100 after data, compare PASS.
  - `schema_map_json` — `xx1.tb_dws_ct_vona_commu_day` (100 rows @ 20230920, seeded
    by the same testdata) → **yy1**; same 0→100 + compare PASS.
  Probed the target afterwards: `csapxxx` and `yy1` schemas were created
  (non-destructively) and each holds the 100-row remapped table.
- **No product change** — the remap wiring was already correct; c-1b is pure
  test-coverage of it. Full suite **306 passed / 12 skipped**; `c1` re-run still green
  (the new warehouses don't affect the pass-through path).

#### M11c-2 — data-path flag variants ✅ (2026-12-14)
- **Scope: the data-migration flag slice of M11c-2** (the model-only + target-DDL
  scenarios — `test-model-STATIS_DATE`, `test-model-statis_month`, hd-has-more-cols —
  follow as **M11c-2b**; they need behavioral/catalog assertions, not the Enterprise
  `\d`-text expects, and one has an arch-sensitive rename count to baseline live).
- **4 sub-scenarios, all LIVE-GREEN** (`e2e_m11.py c2`), each `model` once then N
  `data`+`compare` runs (re-running `data` is idempotent — `delete-before-load`
  defaults true, so the stat-value rows are cleared before each reload):
  - `data_batch_size` — anchor @20230920 with `--read-rowcount`/`--load-batchcount`
    = default, 10/1000, 10/3, 30/1000, 30/2;
  - `data_separator` — default separator then `--column-value-separator '='` (the
    multi-char `use_mc` block is dead code in the Java asset — inside a `COMMENT`
    heredoc — so not ported);
  - `data_extra_where` — `csapdws.t_datasplit` with `--data-where-extra-expression-file`
    on **both** data and compare (so both sides filter identically): `c4= 100`
    @20231122 (matches 3/5 rows), `c3 = 'abc'` @20231123 (2 rows) — real filters, not
    vacuous 0=0;
  - `data_split` — `t_datasplit` across `--data-split-column-expression-file`
    (`minute(to_timestamp(c2,…))`, and a two-line `c3`/`c4` file), `--data-split-column`
    single/multi (`c3,c4`,`c4`,`c3`), and plain runs, over single and range
    (`20231122-20231123`) periods. Split runs read 1/2/3/5-row sub-batches per split
    value, confirming the split actually partitions the read.
  Totals across the group: **19 data PASS, 38 compare PASS, 0 fail**.
- **No product change** — pure test coverage; the CLI flags (`read-rowcount`,
  `load-batchcount`, `column-value-separator`, `data-where-extra-expression-file`,
  `data-split-column[-expression-file]`) were all already wired. Needs the scenario's
  own `.txt` fixtures, referenced in place under `test_scenario_scripts/`
  (`_SCRIPTS`). `test_data_split_new.sh` is byte-identical to `test_data_split.sh`
  (ported once); `test_data_migration_way_big_dataset.sh` (perf_test1 COPY + HDFS) and
  the HDFS tail of `hd_has_more_cols` move to c-3 / M11d. Full suite **306 passed**.

#### M11c-2b — model-only semantics + target wider than source ✅ (2026-12-14)
- **The model-only slice of M11c-2.** The Java scripts verify these by diffing psql
  `\d` / `\d+` output against `output-model-online/*.result.expect` — but those
  expects were captured on the old **Enterprise** target and will not byte-match
  SynxDB4's `\d` (different storage + partition-child formatting). So, per the M11
  acceptance methodology (consistent with Java, not blind byte-exact), these assert
  **catalog/behavioural** state via psycopg2 instead. 3 sub-scenarios, all LIVE-GREEN
  (`e2e_m11.py c2b`):
  - `model_statis_date` (`csaprp.…day4`, pass-through target) — the
    `--drop-before-create` state machine: (1) `true` → pass + table exists;
    (2) **default/no-drop on an existing table → MUST fail** (the model job's
    `create table` errors; asserted rc≠0 — this is the one place an expected job
    FAIL is a PASS); (3) `true` → pass; (4) drop schema, `rename` on a clean schema
    → pass + **no** `vt2hd_` tables; (5) `rename` again → pass + `vt2hd_` rename
    tables present. **Rename count baselined live = 3** (the renamed parent +
    its 2 native partition children `_1_prt_p_20230920/_20230921`); Java's `\d`
    counted 5 on Enterprise — the rename behaviour is correct, only the arch-specific
    child count differs.
  - `model_statis_month` (`csaprp.…day3`, statis_month-partitioned → `csapXXX.…day3`
    via schema-name collapse) — default model creates the table **append-only row**
    (`pg_am.amname = ao_row`), and `--orientation column` flips it to **ao_column**;
    both asserted from the catalog. (On SynxDB4 these migrated tables default to
    `ao_row`, not heap.)
  - `hd_has_more_cols` (port of `…hd_has_more_cols_new.sh`) — model+data+compare on
    `csapdws.t_datasplit`, then `ALTER … ADD` 3 columns the source lacks (via
    psycopg2; assert the target now has 7 columns), then re-migrate: data+compare
    still PASS, proving a **wider target** loads and compares on the common columns.
    The script's leading `clean_hdfs` webhdfs `curl` is a stray cleanup, not a data
    job, so it is dropped.
- **No product change** — pure coverage. New harness helpers: `_dst_exec` (target
  DDL), `_dst_scalar`, `assert_target_exists`, `assert_target_amname`. Full suite
  **306 passed / 12 skipped**. (`test-model-STATIS_DATE.sh` drops+recreates the
  target `csaprp` schema as part of the rename test — non-destructive to the db.)

#### M11c-3a — source loader (boundary/dirty) + boundary pipeline ✅ (2026-12-16)
- **`tests/e2e_init_source.py` gained a second loader, `VSQL_FILES`.** The clean-set
  stays on the `vertica_python` / `split_statements` path; the boundary/dirty
  fixtures are now applied with **`vsql -f`** (`apply_file_vsql`). This is required,
  not cosmetic: `public.tb_dirty_data_2.has0x00.sql` embeds a raw **`0x00`** byte that
  the `vertica_python` text protocol **cannot** transmit — it fails with
  `Severity: ERROR, Message: Invalid message format … pq_getmsgend` (SQLSTATE 08V01).
  `vsql -f` loads the whole file (confirmed live), mirroring how the Java author built
  these source tables by hand. On read-back Vertica returns the `0x00` as `0xff`
  (default strict UTF-8 decode then raises `invalid start byte`) — exactly the
  behaviour `test_data_dirty_2_with_0x00.sh` exercises.
- **The old "COPY block" label was wrong.** `boundrary_data[_2]` and `tb_dirty_data`
  are plain multi-row `insert` scripts (backslash escapes `\N` `\.`, an embedded
  newline, a raw `0x01`); they load either way but go through `vsql` too for one
  uniform dirty-data path. Only `perf_test1` is a genuine `COPY FROM` CSV (stays
  DEFERRED → M11d); `db_init*` are target-side and never ported.
- **Loader safety:** `ON_ERROR_STOP=1` so a partial load never reports success; the
  source password is passed only via the child process's `VSQL_PASSWORD` env (never on
  argv, so it never appears in `ps`); binary path overridable via `V2S_VSQL_BIN`.
- **Baselines captured from the real load** (not pre-assumed), added to `EXPECT`:
  `csapdws.t_boundrary_data`=43, `csapdws.t_boundrary_data_2`=41,
  `public.tb_dirty_data`=6, `public.tb_dirty_data_2`=13. (`count(*)` does not decode
  `c2`, so the `0x00`/`0xff` bytes do not break verification.)
- **`data_boundary` scenario** (port of `test_data_boundary_data_2.sh`, which despite
  its name drives `csapdws.t_boundrary_data`) is **live-green**: model → data
  (gpfdist) → compare → data (select-vsql) → compare → five compare shapes
  (`--compare-do-total-row-count-if-count-a-column false`, `--compare-type count`,
  `--compare-algorithm sum`, `--compare-type specificColumn --compare-column c2`, and
  that + `--compare-algorithm sum`). The specific-column compare validates
  `sum(length(c2))` = 103 on both sides over the boundary values (NULL, empty string,
  backslashes, shell specials, embedded newline).
- **No product change** — source-harness coverage only. New harness: `_T_BOUNDARY`,
  `scenario_data_boundary`, and the `c3` group (`_C3`/`scenario_c3`). Full suite
  **306 passed / 12 skipped**; live `data_boundary` PASS.

---

### M11 remaining sub-tasks (planned) 🔵

Three independent PRs remain. Scenario scripts live under
`tests/fixtures/java_e2e/end_to_end_test/test_scenario_scripts/`. These are
**coverage** slices (no product change expected) except where a new source loader
must be added. Effort estimate is rough and carries real uncertainty — c-3's loader
and the dirty/boundary baselines are the main unknowns; do not treat the counts as a
committed schedule.

**M11c-3 — boundary / dirty / partition (non-HDFS).** Split into c-3a (DONE) + c-3b.

**c-3a — source loader + boundary (DONE, 2026-12-16).** The blocker was building the
DEFERRED boundary/dirty source tables. Resolved: the "COPY/dirty-byte" label was
inaccurate — `boundrary_data[_2]` and `tb_dirty_data` are *insert* scripts (backslash
escapes, embedded newline, raw `0x01`) that load fine; only `tb_dirty_data_2` carries
a raw **`0x00`** that the `vertica_python` text protocol cannot transmit (fails with
`Invalid message format` / `pq_getmsgend`). So `e2e_init_source.py` grew a second
loader, `VSQL_FILES`, applying these four files via **`vsql -f`** (ON_ERROR_STOP,
password only in the child's `VSQL_PASSWORD` env) — faithfully mirroring how the Java
author built them by hand; `vsql` loads the `0x00` row (Vertica then returns it as
`0xff` on read, exactly the behaviour the 0x00 scenario tests). Row-count baselines
captured from the real load: `t_boundrary_data`=43, `t_boundrary_data_2`=41,
`tb_dirty_data`=6, `tb_dirty_data_2`=13. Scenario `data_boundary`
(`test_data_boundary_data_2.sh` — which drives `csapdws.t_boundrary_data`) is
live-green: model → data (gpfdist) → compare → data (select-vsql) → compare → five
compare shapes (row-count toggle, count, sum, specificColumn c2, specificColumn c2+sum).
Still DEFERRED: `perf_test1` (a real `COPY FROM` CSV → M11d) and target `db_init*`.

**c-3b — dirty negative-path (DONE, 2026-12-17).** Baselines captured from a real
run first (not pre-assumed). New harness only (no product change): a pass/fail-aware
step runner `_run_expect` (the counterpart of `_pipeline` for the Java scripts'
`if [ $? -eq 0 ]; then exit` negative steps), plus `scenario_data_dirty`,
`scenario_data_dirty_2`, both added to the `c3` group. Full suite **306 passed /
12 skipped**; live `c3` (boundary + both dirty) PASS.
- `test_data_dirty.sh` — dirty bytes (0x01) on `public.tb_dirty_data`: default data
  **FAILs** (0x01 == default delimiter), then nine variants all PASS — a
  non-colliding separator (`x02`/`|`) × three load ways (gpfdist / select-vsql /
  copy-from), and `--do-replace-0x01` × the same three ways; final target count = 6.
  Matches Java exactly on SynxDB4.
- `test_data_dirty_2_with_0x00.sh` — dirty bytes (0x00) on `public.tb_dirty_data_2`:
  default FAILs; **the `x02` step FAILs on our stack — a DIVERGENCE from the
  Java/JDBC env, which passed it (0x00→`efbfbd`).** Root cause is **Risk #1 driver
  parity**: the gpfdist (default) way reads the source row via **vertica_python**,
  Vertica returns the 0x00 as `0xff`, and the driver's strict UTF-8 decode raises
  `UnicodeDecodeError: can't decode byte 0xff` *before* any delimiter is applied, so
  the separator is irrelevant. The Java comment itself flagged the x02 pass as
  env-specific ("strange in my opinion … in java select with my vertica env"). The
  `select-vsql` path sidesteps the Python decode: plain (UTF8 ext table) FAILs
  (`0xff` rejected), and `--extable-create-encoding LATIN1` PASSes (+ copy-from),
  both landing 13 rows. This is faithful tool behaviour, not a port bug.

**c-3c — demo_3 partition clean-behavior + relative config-path (DONE, 2026-12-17).**
Baselines captured from a real run first (not pre-assumed). New harness only (no
product change): `_run_capture` (captures a run's stdout+stderr, the counterpart of
the Java `run.sh … > temp1.out 2>&1`) + `_check_message` (the expect/unexpect grep),
plus `scenario_demo_3` and `scenario_data_dirty_relpath`, both added to the `c3`
group. Full suite **306 passed / 12 skipped**; live `c3` (boundary + 2 dirty + demo_3
+ relpath) PASS.
- `test_demo_model_data_compare_3.sh` — the heart of the slice. Target schema
  `csapXXX` (mechanism-A collapse). Verifies, **by asserting the SQL the data job
  emits**, how it clears a destination partition before reload:
  - month-/year-partitioned table, migrating on `statis_date` (NOT the partition
    column) → `add_partition(…, '202309'|'2023')` + a scoped `delete … where
    statis_date=… and statis_month|year=…`, never `drop_partition`;
  - `--behavior-option-data-migration-clean-with-trunc-partition` → same, and never
    emits `truncate partition`; `--behavior-option-use-child-partition-table-name`
    → the delete targets the `_1_prt_p_…` child;
  - date-partitioned table (partition col **==** stat col) → `drop_partition(…,
    '20230922')` by default (no add/delete), or `add_partition` + `truncate
    partition` under the trunc flag;
  - non-partitioned table → a plain `delete … where statis_date=…`, never any
    partition verb.
  Plus six `--stat-column-value` format negatives (year=4 / month=6 / day=8 digits),
  each asserted to fail with the exact `invalid stat-column-value` error (not merely
  non-zero). All four target tables settle at 4 rows (clean-before-load idempotent).
  The 4 source tables come from `csapdws.statis_m_y_d_nopart.table.sql` (already in
  `CLEAN_FILES`); `add_partition`/`drop_partition` UDFs verified live.
- `test_data_dirty_new_same_content_but_diff_run_config_path.sh` — the Java `ln -s
  run.sh` aspect is a shell-wrapper concern absent from our in-process driver; the
  portable intent (config + its companions loaded through a **relative, symlinked**
  path) is asserted by symlinking the generated config dir into a scratch CWD and
  driving the 0x01 dirty subset with `--config ./v2h-current.json` (default load
  FAILs, `x02` PASSes, count 6).

**M11d — HDFS way.** Infra is already live-proven end-to-end (Vertica EXPORT →
webhdfs → datalake_fdw → SynxDB, 5/5 exact; CoreDNS fix in place — see risk register
§5), so this is mostly executing the scenarios. `perf_test1` COPY fixtures get built
with the c-3 loader. Scripts:
- `test_data_split_hdfs.sh`
- `test_data_split_hdfs_2.sh`
- `test_data_migration_way_big_dataset.sh` — big_dataset over 4 migration ways (+ `perf_test1` COPY)
- `test_pipeline_model_data_compare_case_hd_has_more_cols.sh` — the HDFS tail of hd_has_more_cols (its non-HDFS head landed in c-2b). **Correction:** an earlier draft named `..._new.sh` here, but `_new.sh` has NO HDFS steps — the real HDFS tail is only in the non-`_new` script.

**M11d-a — data_split_hdfs (DONE, 2026-12-18).** New harness only (no product
change): `tests/e2e_m11.py` grew the HDFS-way env/helpers (`_hdfs_host` …
`_hdfs_opts`, and `_clean_hdfs` = a recursive WebHDFS DELETE, the port of the Java
`clean_hdfs_testdata` run before every step so a re-EXPORT does not hit 'directory
exists'), a `self_test_source_with_hdfs` source warehouse (HDFS way configured in
the config file, not the command line), and `scenario_data_split_hdfs` +
`scenario_data_split_hdfs_2`, both added to a new `d` group. `scenario_data_split_hdfs`
runs csapdws.t_datasplit through: baseline gpfdist data+compare, HDFS basic, the four
data-split variants over HDFS (expr-file `minute(to_timestamp(c2,…))`, a multi-line
split-column file `c3\nc4`, `--data-split-column c3,c4` over a `20231122-20231123`
range, `--data-split-column c3`), the in-config-file HDFS warehouse, and
`--hdfs-tabledata-clean-action execute` run twice for idempotency — all 9 steps
live-green (compare count + last-N sum match 5/5 both ends). `scenario_data_split_hdfs_2`
mirrors the Java script's live portion (everything after its first HDFS step is dead
code behind `exit 0`): model → baseline → one HDFS step. Default suite **306 passed /
12 skipped**; live `d` group PASS (exit 0).
- **Env divergence (faithful, not a port bug):** the Java EXPORT URL cluster was
  empty (relying on Vertica's configured default namenode); this CE source has none,
  so every HDFS step passes an explicit `--hdfs-folder-root-cluster-name <host>:9870`.
  The datalake_fdw read-in fields (rpc 9000, auth=simple, read-user=source user) are
  JobContext defaults already correct for this env, so the whole HDFS way is driven
  through CLI flags alone (no post-parse ctx injection). Java script 2's `mycluster`
  DSN cluster alias has no equivalent here; the real `<host>:9870` exercises the same
  `--hdfs-folder-root-cluster-name` override path. HDFS cluster from `V2S_HDFS_*`
  (defaults: 10.14.3.201, webhdfs 9870, folder-root `/test/v2s_e2e`).

**M11d-b — big_dataset + perf_test1 COPY loader (DONE, 2026-12-21, PR #34).** Harness
only (no product change). `tests/e2e_init_source.py` gained a third source loader,
`load_perf_test1`: it CREATEs `public.perf_test1` from the committed fixture (whose
only live statements are `drop` + `create`; the `copy … from '…1w.csv'` line is a
comment, and that 10k-row CSV was never committed) and then bulk-loads `V2S_PERF_ROWS`
deterministic rows (default 2000; odd `c`-columns varchar, even int, `last_update`
timestamp) with Vertica `COPY FROM STDIN` — the port of the Java manual CSV-COPY step.
`perf_test1` moved out of `DEFERRED` into the init flow + `EXPECT` (post-load row-count
check); only the target-side `db_init*` stays deferred. `tests/e2e_m11.py` gained
`scenario_big_dataset`: one model (drop-before-create), then a FULL-TABLE (no
stat-column) data + compare across all four `--data-migration-way` values — default
(gpfdist), `select-together`, `select-fetch`, `hdfs` (clean-action=execute, HDFS
cleaned first) — plus a final target-count assertion; added to the `d` group. Live-
green (source init `perf_test1`=2000 rows; all four ways data+compare PASS — compare
verifies `count(*)` + last-N string/number columns `sum(c50)`/`sum(length(c49))`/
`sum(c48)` equal on both ends); default suite **306 passed / 12 skipped**.

**M11d-c — hd_has_more_cols HDFS tail (DONE, 2026-12-21).** Harness only. The non-HDFS
head of `hd_has_more_cols` (migrate `csapdws.t_datasplit`, ALTER the target to add 3
columns the source lacks, re-migrate) already landed in M11c-2b (`scenario_hd_has_more_cols`,
catalog col-count assertion). This adds `scenario_hd_has_more_cols_hdfs` (in the `d`
group): self-contained model + widen-target, then the HDFS data way **into the wider
target** — basic, then `--data-split-column c3` — comparing each time, proving the HDFS
way loads a target with more columns than the source migrates. Kept separate from the
c2b head so the c2b group stays HDFS-free. Live-green (widen → 7 cols; hdfs basic +
hdfs split c3 data+compare PASS); full `d` group (4 scenarios) PASS; default suite
**306 passed / 12 skipped**. **With this, M11d is complete.**

**M11e — python job + negative + offline + wrap-up.** *(Scope reassessed
2026-12-21 — most of the original list turned out to be ALREADY covered; see below.
Confirmed by reading the Java scripts + cross-checking the repo's existing offline
corpora.)*

**Already covered — do NOT re-port (verified byte-exact in the existing offline
corpora):**
- `test-offline-mode.sh` (7 DDL-conversion variants: default / `--table-distribution-column`
  / `--table-partition-column` / `no_partition_column` / `DISTRIBUTED_REPLICATED` /
  `DISTRIBUTED_RANDOMLY` / no-schema-map) → **`tests/test_offline_model_corpus.py`**
  parametrizes all 7, byte-exact, runs by DEFAULT. ✅
- `test-pythons.sh` + `-manual-work` + `-quick-dev-verify` + `-tablename` (the 4
  `python`-job conversion scripts) → **`tests/test_python_corpus.py`** (opt-in
  `V2H_CORPUS=1`) parametrizes every conversion variant byte-exact: schema-map on/off,
  with/without getConnection, 2DSN, nested sub/sub-sub dirs, `sp_*` (collate"C" +
  partition), no-collate"C", `change-drop-partition`, the **`tablename`** subtype, and
  the **manual-python** passthrough. ✅ (The two `python_script` fixture trees —
  `fixtures/python_corpus/...` and `fixtures/java_e2e/...` — are **byte-identical**.)
- **schema-MAP mechanism B** (`do-schema-map-in-script=true` + the 3694-row per-table
  CSV `schema-table-name-map-config-file`) → already the corpus `self_test_target`
  config; produces the committed `.expect` byte-exact. ✅ (An earlier plan draft listed
  this as outstanding M11e work — that was a misread; it is done.)
- The python conversion steps interleaved in the demo scripts (incl. the
  `--behavior-option-python-conversion-change-drop-partition` variant) → same corpus. ✅

**Genuinely remaining M11e work — split into PRs:**
- **M11e-1 — `test_negative_scenario.sh` blocks A/B/C (DONE, 2026-12-21, this PR).**
  Destructive-safety proofs, one `e2e_m11.py` scenario (`negative`, in the new `e`
  group): **A** wrong stat-column must NOT delete data (expected-FAIL on the bad-stat-col
  data step + compare asserting 20231122 survives and the hand-deleted 20231123 now
  mismatches); **B** model negative paths (bad dist-col / nonexistent table / no
  `--include-table`) must NOT re-create the dropped tables (`to_regclass` existence
  asserts, replacing the Java `\d`-diff); **C** data negative paths (nonexistent period
  / bad stat-col / no args) must NOT reload the emptied tables (count=0 asserts —
  arch-neutral). KEY semantics preserved: the negative steps run with NO rc-check —
  correctness is proven by the catalog/count state AFTER, not the exit code; setup steps
  are strict. Target schema is csapdws (pass-through), not the Java csapXXX. One real
  arch-difference fixed: `statis_date` is varchar on SynxDB4, so the target-side DELETE
  must quote the value (`='20231123'`) — a bare integer errors on PG14 strict typing
  where the Java HashData env auto-cast it. Live-green (A1 FAIL / A2 PASS / A3 FAIL /
  A4 FAIL; B both tables absent; C both counts 0); offline suite 306 passed / 12 skipped.
  Block **D** (python-conversion negatives — `--include-python` existing vs nonexistent)
  is OFFLINE and moved to **M11e-3** (driving `ApplicationPythonMigrationJob` directly,
  where the folder-root output re-rooting is handled — through `entry.run` an absolute
  output path is re-rooted and produces nothing).
- **M11e-2 — the two python demos (DONE, 2026-12-21, this PR).** After dedup, two thin
  catalog-asserted LIVE scenarios in the `e` group: `scenario_demo_python` (`#1`) —
  collate"C" ON by default puts `COLLATE "C"` on every target char/text column, and OFF
  via **both** the CLI `--do-add-collateC false` **and** the `self_test_target_no_collateC`
  config warehouse (a distinct wiring path) omits it, with a default-collateC
  data+compare to prove the table still works; `scenario_demo_python_2` (`#2`) — MODEL-side
  `--table-partition-column statis_date` makes the target partitioned on that column, while
  `--behavior-option-table-create-ignore-specify-partition-column true` leaves it NOT
  partitioned, then a data+compare on the partitioned table. Asserted via the target
  catalog (`pg_collation` / `pg_partitioned_table`), replacing the Java psql `\d` diff
  (the committed `\d`-expects are Enterprise/HashData-format and won't byte-match SynxDB4).
  Not re-done (already covered): the commu_day pipeline (`scenario_commu_day`), `#2`'s
  data-clean drop/trunc/child-partition matrix (`scenario_demo_3`, c-3c), and all the
  python-conversion diffs incl. `change-drop-partition` (`test_python_corpus.py`). Added a
  `self_test_target_no_collateC` warehouse to the e2e config. Live-green (`#1`: 36/36 then
  0/36 then 0/36 + data/compare PASS; `#2`: part_col=statis_date / not-partitioned +
  data/compare PASS); full `e` group PASS; offline suite 306 passed / 12 skipped. (The
  Java `#2` step-9 stale-`$run_result_code` grep bug is moot — we assert via catalog, not
  by grepping emitted SQL.)
- **M11e-3 — offline python negatives + corpus gap-fill (DONE, 2026-12-21, this PR).**
  New `tests/test_python_negative.py` (3 tests, default-run, drives
  `ApplicationPythonMigrationJob` directly as `test_python_corpus.py` does): (1)
  whole-DIRECTORY conversion (no `--include-python`) converts every `*.py` in the input
  tree — the corpus only ever does per-file `--include`; (2) `--include-python` on an
  existing name produces only that file, the other is NOT produced; (3) `--include-python`
  on a nonexistent name produces no input script and does not raise (the Java
  `test_negative_scenario.sh` **block D** intent; the Java step had no rc-check, and the
  tool returns a clean "nothing matched" failure — asserted on the OUTPUT, not the rc).
  Fast + default-run: a two-file light input subset and a no-map config copy (the heavy
  3694-row schema-table map is cleared and `do-schema-map-in-script` turned off — these
  tests assert file presence/filtering, not byte-exact content, which is the corpus's
  job). Full suite now **309 passed / 12 skipped**.
- **M11e-3 follow-up (2026-12-23) — three python assertions the Java scripts make and
  we did not.** New `tests/test_python_directory.py` (11 tests, default-run, ~1.5s):
  (1) whole-directory run with schema mapping ON, all 7 non-manual scripts byte-exact vs
  `.expect` (`test-pythons.sh`); (2) `hdPythonFunctions.py` symlinked beside the scripts
  at every output level (`test-pythons.sh`); (3) `--do-add-collateC false` on the command
  line, byte-exact vs `.no.collateC.expect` (`test_demo_model_data_compare_python.sh`).
  Fast because the map CSVs are reduced to tables occurring in the scripts. Not covered:
  the corpus does not reveal state leaking between scripts (removing the per-file context
  reset still passes). No product change. Full suite **320 passed / 12 skipped**.
- **SQL rewrite fixes (2026-12-24) — deliberate deviations from Java.** Parsing the
  converted SQL with a SynxDB4 4.5.5 parser showed that some faithful output is invalid,
  and that some `.expect` files recorded it. Fixed in both shipped `v2h.json` copies, with
  17 `.expect` files corrected (one line each); tests in
  `tests/test_conversion_rule_fixes.py`:
  1. `getdate()` became `now()()` (unescaped parentheses in the rule).
  2. `varchar (60)` / `char (60)` got `collate "C"` twice. Affects `model` too.
  3. `zeroifnull(a)` became `zerocoalesce(a)`; now `coalesce(a, 0)`.
  4. `create local temporary table ... on commit preserve rows as select` got the
     compression and tablespace clauses twice (`create_temporary_table_ddl.py`).
  5. `datediff` / `timestampdiff` with a quoted unit were not converted. One rule per
     unit now covers both functions, quoted or not, with aliases, and emits the
     lower-case name: the target's `timestampdiff_ss` counts any other value as seconds.
     Units it lacks (quarter, millisecond, ...) are left unconverted.

  6. (follow-up PR) `AS SELECT` is now matched in any case. Java matched lower case only,
     so upper-case `CREATE TABLE ... AS SELECT` got the storage clauses after the query.
  7. (follow-up PR) Same for `AS (SELECT ...)`, `AS WITH ... SELECT` and
     `AS /*+hint*/ SELECT`.

  Open: rules emit `oracle.regexp_*`, which needs `create extension orafce`; SynxDB4 does
  not ship orafce yet, so those rewrites are untested on the target. SynxDB4's default
  tablespace is `pg_default`; `dfs_tablespace` in the sample configs is the 3.x name.

**N/A — not ported:** `test_demo_model_data_compare_python_2_4x.sh` — the `_4x`
Enterprise (4X disaggregated) variant targets `self_test_target_4x`; our target is MPP
(`v4x=False`) with no 4X warehouse equivalent, and it reuses `#2`'s `\d` expects which
would not match a 4X layout. Skipped, consistent with the other Enterprise-only assets.
(The stale hardcoded creds in `#2`/`#3` — `192.168.192.233` / `db1test_hashdata` — are
never carried over; all connections are env-driven.)

Already covered — listed only so they are not re-done: `test_data_split_2.sh` just
adds `select-vsql` over `test_data_split.sh` (covered in c-1); `test_data_split_new.sh`
is byte-identical to `test_data_split.sh` (covered in c-2).

---

## Risk register (verify with real data; do not assume)

1. **Vertica driver parity** — `vertica-python` vs the Vertica JDBC driver. Type
   mapping, fetch behaviour, dirty data / `0x00` / invalid UTF-8
   (`unicode_error`), NUMERIC/FLOAT/TIMESTAMPTZ precision (`binary_transfer`).
   Fallback: reuse the `vsql` binary (select-vsql mode). *Verify by M4/M7.*
2. **opengauss target** — Java uses `org.opengauss.Driver`; no equally mature
   Python driver. Confirm whether opengauss targets are still used before porting
   that path. *M4: meta `opengauss` is routed to psycopg2 (PG wire protocol); the
   M4 live smoke validated the psycopg2 system-db path against SynxDB/Cloudberry,
   but parity vs a real `org.opengauss.Driver` server is still unchecked.*
3. **H2 system db** — Java-only embedded DB; replaced in M4 (sqlite / psycopg2;
   h2 rejected). ✅ decision landed and the **psycopg2 system-db path is live-
   verified** (M4 smoke); a real opengauss-server smoke is still untested.
5. **HDFS data path — the two halves use DIFFERENT transports (key principle).**
   The HDFS "way" is a round trip with asymmetric mechanisms:
   - **Source write-out: Vertica `EXPORT TO PARQUET` uses webhdfs (HTTP).** Vertica's
     `hdfs://host:port` connector talks **webhdfs over HTTP**, not the HDFS RPC/IPC
     port. Giving it the RPC port 9000 errors ("making an HTTP request to a Hadoop IPC
     port"); it must be the namenode HTTP port (9870). A webhdfs *write* then 307-
     redirects to a **datanode by its advertised hostname** (`10-14-3-201:9864`).
   - **Target read-in: SynxDB imports via a `datalake_fdw` foreign table
     (its "GPHDFS"/HDFS external table) using HDFS RPC/libhdfs**, reaching datanodes by
     their `xferaddr` **IP** (`10.14.3.201:9866`).
   **Live findings 2026-12-11** (env `10.14.3.201`, simple auth, NameNode 9870 active,
   passwordless SSH): (a) the tool's current dst read emits `gphdfs://` PARQUET, but the
   live target Apache Cloudberry 2.5.5 (`192.168.195.236`) has **no
   gphdfs**, only `datalake_fdw` 1.0 — so dst read must move to `datalake_fdw`. The
   datalake_fdw read was **live-proven** against the existing regression parquet
   (`/user/hive/warehouse/test_db.db/parquet_snappy_test/`): `count=100, sum(id)=5050,
   sum(amount)=40661.50`. (b) the **Vertica `EXPORT TO PARQUET` write-out is infra-
   blocked FROM THIS Vertica**: webhdfs redirects writes to the datanode **hostname**
   `10-14-3-201`, which the Vertica K8s CE pod could not resolve → the export hung. The
   datanode IP `10.14.3.201:9864` is reachable (same IDC); only the name was missing.
   **RESOLVED 2026-12-11**: added a CoreDNS `hosts` record `10.14.3.201 10-14-3-201`
   (+ `fallthrough`) to the `coredns` ConfigMap in `kube-system` on the K8s master
   `opm-k8snode-01` (ssh key `/root/id_rsa_IDC`; backup
   `/root/coredns-backup-20261211-140127.yaml`; `reload` plugin auto-applied). After
   that, **Vertica `EXPORT TO PARQUET` to `webhdfs://10.14.3.201:9870/...` succeeds**
   (3 rows, 0.6s, parquet file verified on HDFS). So **both halves now work**: src
   write-out (Vertica webhdfs) and dst read-in (datalake_fdw) — the full round-trip
   e2e is achievable. (datalake_fdw never needed the name: it uses RPC + datanode IP.)
   **IMPLEMENTED & live round-trip e2e PASSED 2026-12-11** (`feat/m7c-hdfs-datalake-fdw`,
   `tests/live_smoke_m7c_hdfs.py`): dst read moved from `gphdfs` to `datalake_fdw`. The
   gphdfs branch in `_load_with_gpfdist` is replaced by a `CREATE FOREIGN TABLE (LIKE
   target) SERVER … OPTIONS (filePath, format 'parquet', compression, enableCache
   'false')`; the shared FDW/SERVER/USER-MAPPING are created once in `do_it`
   (`_ensure_datalake_fdw_objects`) before the concurrent split threads (per-split only
   the uniquely-named foreign table, so no race). Four real issues the live e2e
   surfaced (each fixed/flagged, all empirically confirmed — not assumed):
   1. **Export row count**: `EXPORT TO PARQUET` returns a one-row "Rows Exported"
      result set, NOT an update count, so `cursor.rowcount` stays -1 and `execute_new`
      reported -1 → the tool treated a *successful* export as failed. Fix: new
      `executor.execute_export_rows` fetches the count (Java JDBC `executeUpdate`
      returned it directly — port-fidelity gap).
   2. **`data_transfer_protocol 'false'`** is a REQUIRED server option for simple-auth
      HDFS (matches the regression case); without it the segment's HDFS client fails
      `hdfsOpenFile errno=5`.
   3. **Read permission**: Vertica EXPORT writes parquet **mode 0660 owned by its HDFS
      user** (e.g. `dbadmin`), so a datalake read as `gpadmin` has no permission →
      `hdfsOpenFile errno=5`. Fix: `hdfs_read_user` ctx field (the user-mapping HDFS
      identity), defaulting to the source (Vertica) user who owns the files. Proven:
      read as `gpadmin` fails, as `dbadmin` succeeds.
      **Two further HDFS-permission caveats — FLAGGED, not verified here (do not assume):**
      - **(a) Export write permission on the target dir.** The export itself must be able
        to WRITE the target HDFS directory as Vertica's HDFS identity. This box's e2e
        wrote under `/test`, which happens to be world-writable (0777), so a *restricted*
        export dir was never exercised. In production the export path (`hdfs_folder_root`
        + the per-split subdir) must be writable by Vertica's HDFS user, or
        `EXPORT TO PARQUET` fails before any datalake read happens. Not tested on a
        non-0777 dir.
      - **(b) Alternative to reading as the owner (not implemented).** Instead of
        `hdfs_read_user` = the owner, the exported files could be made group/world-
        readable so datalake can read as any user — e.g. set the HDFS write umask
        (`fs.permissions.umask-mode`) so EXPORT writes 0644, or `chmod` the export dir
        after the write via webhdfs `SETPERMISSION`. The tool deliberately takes the
        read-as-owner route instead (one config value, no extra HDFS calls); this
        alternative is recorded as an option, not coded or tested.
   4. **Integer width (a cross-path FINDING, not a datalake bug)**: Vertica `INT` is
      **64-bit** → parquet INT64. The foreign table is `(LIKE target)`, so the target
      column type must be **bigint**; an `int4` target silently corrupts the binary read
      (ids read as scrambled 0..4 instead of 1..5). Text/CSV paths are lenient; the
      parquet binary path is NOT. Vertica meta already classifies int (OID 6) as
      bigint-class, but the schema-migration DDL comes from Vertica `EXPORT_OBJECTS`
      (emits `int`) + user convert rules — **those convert rules MUST map Vertica
      int→bigint**, or every path loses fidelity and the parquet path corrupts. Proven:
      `id int4` target → corrupt; `id bigint` target → exact 5/5 rows.
   Live e2e result: Vertica EXPORT→HDFS→datalake_fdw→SynxDB, 5/5 rows exact across
   bigint/varchar/numeric. 259 unit tests green.
4. **regex rules (94, not 135)** — Java `$1` + Java regex syntax vs Python
   `\g<1>`/`re`. Compat layer done (M1); engine done (M5) with per-converter
   fixtures from `config/v2h.json`. Still open: whole-file `.expect`-corpus
   regression, which needs the DDL path (M6). *Verify in M11.*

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
- **2026-12-09** — M4 done (✅). User supplied both live clusters, so the pending
  live smoke was run. Added `tests/live_smoke_m4.py` (env-cred'd, not pytest-
  collected): drives the real `connection.py` + `sysdb.py` against a live
  **Vertica 25.3.0-8** source + live **SynxDB / Cloudberry 2.5.5** target, with a
  **dedicated throwaway postgres system db** — connect both, `init`/`add_job`/
  `query_job`/`update_job`/date-range/operator-list all pass (exit 0). The smoke
  **found a real portability bug**: `query_job`'s empty-date path emitted
  `'0000-01-01'`, which Postgres/Cloudberry reject (`DatetimeFieldOverflow`); the
  98 sqlite unit tests missed it (sqlite compares timestamps as strings). Fixed by
  skipping the date predicates when no date is given. Also surfaced an operational
  caveat: the unqualified `jobs` table name collides with a user table if the
  metadb shares a database (the live `gpadmin` db had an unrelated 50k-row HR
  `jobs` table) — the system db must be a dedicated database/schema; the smoke
  isolates it. Unit suite unchanged (**98 passed**) after the fix.
- **2026-12-08** — M5 done (`sqlprocess/` rewrite engine). Ported the
  config/regex-driven converters from `SQLConverter` (function/datatype/
  datatype-v2/schema-map/table-map/null) + `SQLScriptReader`, on top of
  `java_regex`. Scoped out of M5 (stated in the M5 detail): DDL-object parsing
  (M6), python-app converters (M9), table-name extraction (M7), `SQLExecutor`
  glue (M6/M7). Corrected the rule count 135 → **94** (real `config/v2h.json`).
  19 new tests from real rule fixtures (incl. two faithful case-sensitivity
  quirks); suite **102 passed**. Branched off `main` (independent of M4);
  delivered as its own PR. Note: this PR and the M4 PR both edit the plan's
  progress log, so whichever merges second may need a one-line doc merge.
- **2026-12-09** — doc merge done: M5 rebased onto `main` (which now contains
  M4, merged via PR #6). The only conflict was this `PORTING_PLAN.md` (status
  table + risk register + progress log); resolved to keep both M4 ✅ and M5 ✅.
  After the rebase the combined unit suite is **117 passed** (98 M4-inclusive +
  19 M5).
- **2026-12-09** — M6a done (`feat/m6a-ddl-model`, pure logic, no live DB). Ported
  the DDL object model (9 `DDLObj` subclasses; `convert()` is the one render
  contract) + `SQLConverter.do_parse` + `do_native_conversion`. Three deliberate,
  tested deviations from the Java original: (1) a **V25 namespace pre-pass** —
  EXPORT_OBJECTS on Vertica 25 prints three-part `default_namespace.<schema>.
  <table>` (four-part for COMMENT ON COLUMN); it is auto-detected from the dump and
  stripped to two-part, and is a no-op on a pre-V25 two-part dump, so the Java-era
  regexes still apply; (2) drop inline `PRIMARY KEY … DISABLED` (Java left it,
  which fails on the target) and keep `DISTRIBUTED BY` on SynxDB 4.5 (its
  `version()` has no "Enterprise" → not v4x); (3) a **deterministic** distribution
  key: the SEGMENTED `_super` projection wins, else the first SEGMENTED projection,
  and an UNSEGMENTED projection never nulls a found key — the Java version let the
  last projection in traversal order win, so an UNSEGMENTED projection emitted after
  the super one would silently drop the key (M6 design §8.4). Verified against a
  real V25 EXPORT_OBJECTS fixture (built on the live 25.3 cluster, schema `v2s_m6`)
  plus focused unit tests; suite **159 passed** (+42 M6a: 19 DDL objects, 11
  CreateTable, 12 native-conversion). Deferred to M6b: orchestration, execute-only
  `SQLExecutor`, online e2e, and the config-layer `partition_rule` / Vertica-type
  map entries (only validated against a live target there).
- **2026-12-09** — M6b done (`feat/m6b-schema-migration`, live DB). Ported
  `SQLExecutor`'s execute-only primitives (`sqlprocess/executor.py`) and
  `SchemaMigrationJob` (`migrate/schema/schema_migration_job.py`): online mode
  pulls each include-table via `SELECT EXPORT_OBJECTS('', '<name>')`, converts
  (native → table-map → schema-map → function), and executes on the target;
  offline mode converts pre-existing files. Settled the config layer against the
  LIVE SynxDB 4.5: probed every type, then wrote `config/vertica25_datatype_map.json`
  — long varchar→text, (long) varbinary→bytea, geometry(N)/geography(N)→
  geometry/geography (PostGIS present, only the Vertica size modifier is rejected),
  int→bigint; uuid/interval/timestamptz/bytea are native. Deliberate deviation:
  `execute_sqls` skips blank/comment-only blocks (the converter emits '' for
  dropped objects and RawDDL passes comments through; a driver raises "can't
  execute an empty query" on either — a live probe surfaced exactly this on the
  fixture's '--' banner). Unit suite **172 passed** (+14: executor 9, job 5). The
  acceptance oracle `tests/live_smoke_m6b.py` ran the whole `v2s_m6` schema online
  (V25 10.14.6.202 → SynxDB 192.168.195.236) and all checks passed: 3 tables + 4
  list-partition children, distribution keys = the SEGMENTED super projections,
  rep_sales list-partitioned, proprietary types mapped, comments preserved.
- **2026-12-10** — M6a (PR #7) and M6b (PR #9) both merged to `main`. M7 started;
  split into M7a/M7b/M7c (user chose: three-way, HDFS port-only, each its own PR).
- **2026-12-10** — M7a done (`feat/m7a-data-deps`, data-dependency layer). Ported
  `TableMeta`/`ColumnMeta`, `PerfStats`/`PerfStatsHdfs`, and the `SQLExecutor` data
  helpers (`get_table_meta`, `get_escape_col_query_str`, `is_partition_table`,
  `get_partition_column_name`) + 5 JobContext getters. Two things a live DB settled:
  (1) the class-of-type test is reimplemented against Vertica catalog OIDs (DB-API
  `type_code`), not `java.sql.Types`, verified on live 25.3; (2) a deliberate
  deviation from Java's `isV4X()` for the partition catalog — Java's
  Cloudberry+Enterprise heuristic is wrong for Apache Cloudberry 2.5.5 / SynxDB 4.5
  (it says Cloudberry but not Enterprise → isV4X=False) which uses PG14-native partitioning
  and has removed `pg_partition`; so the probes now detect the catalog shape
  (`_target_uses_legacy_partition_catalog`) instead of reading `is_v4x`, which keeps
  the DDL `v4x=False` (DISTRIBUTED BY) correct while taking the native partition path.
  Also corrected the plan: `SQLConverter.getTableNames`/`getVarDef` belong to M9
  (only `ApplicationPythonMigrationJob` calls them), not M7. Unit suite **212 passed**
  (+40). Acceptance oracle `tests/live_smoke_m7a.py` passed against live V25
  (metadata + OID classification) and live SynxDB 4.5 (native partition probes,
  `pg_partition` confirmed absent).
- **2026-12-10** — M7a merged (PR #10). M7b done (`feat/m7b-data-core`, core online
  data path). Ported `DataMigrationJob`: `do_it` online orchestration (multi-table ×
  stat-column-value × data-split, data-split subtasks on a `concurrent.futures`
  thread pool), `migrate_one_split` (count/sample/try-get-anyway logic + streaming
  read), the batch read→write→load loop, per-char escape (`\n`/`\N`/`\.`/`\`) +
  0x00/0x01 replace, `load_table_data` with both the `COPY FROM` path (psycopg2
  `copy_expert`) and the gpfdist external-table path, plus `clean_before_load`,
  `adjust_separator`, `do_workaround` (issue-2484), the final-result message, and
  `start_gpf_dists`. JDBC→DB-API notes: `getString`→`str` (None kept); select-fetch
  and select-together collapse to one `fetchone` streaming loop (vertica_python always
  streams). offline mode + select-vsql + hdfs raise `NotImplementedError` (M7c).
  **Live e2e `tests/live_smoke_m7b.py` passed — BOTH load paths** (V25 → SynxDB 4.5;
  the tool runs ON the SynxDB coordinator host `192.168.195.236`, so the target
  segments can fetch from this host's gpfdist): Phase 1 **COPY FROM** — 7-row boundary
  table (backslash, embedded newline, literal `\N`/`\.`, NULL, numeric) round-trips
  value-for-value; Phase 2 **gpfdist external table** — benign 5-row table (CSV can't
  unescape, so benign), full start-gpfdist → CREATE EXTERNAL TABLE → INSERT → post-insert
  row-count check → drop, row count exact incl. NULL. Both exercise the multi-batch
  loop. Unit suite **229 passed** (+17). (gpfdist start initially failed only because
  the derived log dir `folder_root/subdir/log_folder/gpfdist` didn't exist — app-startup
  concern, created in the smoke; no code change. The faithful `gpfdist://IP:PORT///*`
  URL with empty separate-gpfdist path segments is tolerated by gpfdist.)
- **2026-12-10** — M7b merged (PR #11). M7c done (`feat/m7c-data-remaining`): the
  remaining `DataMigrationJob` paths — `select-vsql` (vsql subprocess, escaping in SQL,
  one file, license-tolerant), `hdfs` (EXPORT TO PARQUET + gphdfs external table,
  **port-only, no Hadoop here**), and offline mode (load pre-exported local files). +8
  ctx getters. 6 new wiring tests replaced the 3 "not implemented" stubs; suite **232
  passed**. vsql path live-tested V25→SynxDB 4.5 (`tests/live_smoke_m7c.py`): boundary
  data round-trips via SQL-side escaping + COPY FROM. Made vsql's `-C` a ctx flag
  `vsql_load_balance` (default True = Java); on this box's K8s LB, `-C` redirects vsql
  to an unreachable backend (SSL timeout) so the live run turns it off — the run first
  failed loud (correct), then passed. With M7a/M7b/M7c, M7 is complete; next is M8
  (data comparison).
- **2026-12-11** — M8 (data comparison) **code-complete** (branch
  `feat/m8-data-comparison`; not yet pushed). Ported `DataComparisonJob` to
  `migrate/compare/data_comparison_job.py`: `--compare-type` dispatch over
  `count`/`specificColumn`/`lastNotNullStrNumColumn`/`lastNStrNumColumn`, one aggregate
  query per side (`count`/`sum`/`avg`, `length()` for string columns), stat-column
  WHERE + partition child-table name derivation (`statis_date`→month/year), extra-where
  merge, optional `count(*)` prefix, per-value compare via `data_utility.compare_value`;
  per-table error → FAIL + continue. Added the four compare-only `executor` helpers
  (`find_last_not_null_str_num_column` [kept bug-for-bug: returns the *first* qualifier],
  `find_last_n_str_num_column`, `is_{number,string}_class_type`) and 9 `context` getters.
  Faithful-port fix: a `%s`-count-aware `_format_summary` so the error handler doesn't
  crash where Java's lenient `String.format("", args)` wouldn't. 25 new tests (9 executor
  + 14 job + 2 context); suite **257 passed**. **Live smoke PASSED** (`live_smoke_m8.py`,
  V25 vs SynxDB 4.5: identical data → PASS incl. `sum(id)`/`sum(length(v))`/`count(*)`
  matching across both engines; one deleted target row → FAIL). M8 ✅ (code-complete +
  live-verified). Branch `feat/m8-data-comparison`, local commit — awaiting push + PR.
  `find_last_not_null_str_num_column` Java bug **FIXED** (user-approved after a live
  probe showed it caused a false PASS in `lastNotNullStrNumColumn` mode); re-verified
  live (now catches the diff). Test updated.
- **2026-12-11 (HDFS finding, no code change — deferred per user)** — now that an HDFS
  env exists (`10.14.3.201`, NameNode active, passwordless SSH; the
  `xs-datalake-fdw-*` regression cases use it), probed the M7c HDFS
  path against the real target: the tool's HDFS *read* side emits a **`gphdfs://` …
  FORMAT 'PARQUET'** external table, but the target **Apache Cloudberry 2.5.5 has NO `gphdfs`** — only **`datalake_fdw` 1.0** (what the regression
  case uses). So the HDFS path as written cannot run on this target without switching
  the dst read to `datalake_fdw` (a design change), and the source Vertica→HDFS
  `EXPORT TO PARQUET` connectivity is separately unverified. **User decision: keep the
  HDFS path gphdfs port-only and defer** (revisit at M11 or when a gphdfs-capable
  target / the datalake_fdw adaptation is in scope). Recorded in the risk register.
- **2026-12-24** — python job: added a conversion check (`conversion_check.py`, not in the
  Java tool). SQL the block scanner does not recognise used to pass through unchanged
  while the script was reported PASS; it is now listed with Vertica-only syntax left in
  the output, in `<output>/conversion_check.txt` and as `[WARN]` log lines. Report only:
  converted scripts, job result and exit code are unchanged. Tests:
  `tests/test_python_conversion_check.py`.
- **2026-12-24** — python job: first execution test on a real target.
  `tests/e2e_python_app.py` converts `fixtures/python_e2e/app_sample.py`, runs the result
  on SynxDB4 4.5.5-rc.4 and checks the tables it builds (**live-green**; the same test
  fails on the code before the 2026-12-24 conversion fixes). Not covered: the customers'
  own `hdPythonFunctions` library, the schema-table map, and `oracle.regexp_*`.
  The `e2e_m11.py` groups were rerun on SynxDB4 the same day: all pass except `c3`, where
  `data_dirty_2` is **intermittent**, also on the code before those fixes. The separator
  check samples `limit 3` rows without an order through vertica_python, and fails when
  the sample includes the 0xff row, even for `select-vsql`. Not fixed.
- **2026-12-24** — python job: `tests/e2e_python_sql.py` runs 133 statements on Vertica and
  their converted form on SynxDB4 and compares the results: function rules, table DDL, DML,
  partitions, and the INSERT ... SELECT of a customer script. 26 known differences are
  listed in the test as `gap`; they are reported and do not fail the run.
- **2026-12-24** — fixed the conversion gaps that comparison found (not in Java): integer
  division lost the fraction; `regexp_replace` with a one-character pattern such as `.`
  replaced the literal character; `week()` and week differences used Monday weeks; the
  ORDER BY of a window function was removed from `CREATE LOCAL TEMPORARY TABLE ... AS`
  (wrong ranking, no error); SEGMENTED BY / UNSEGMENTED / ORDER BY on an ordinary table,
  UNSEGMENTED and ON COMMIT DELETE ROWS on a temporary one, and PARTITION BY without
  parentheses were rejected by the target. Ten `.expect` files changed accordingly.
  Still open, as `gap` in the test: `::numeric(10,2)` gets `::text`, functions that need
  orafce, `timestamp + n`, `hour()`, varchar = number, `::datetime`, CREATE TABLE LIKE,
  and dates before 2000 in the target's `timestampdiff_ss`.
- **2026-12-24** — data job: the separator check no longer fails on a sampled row that is
  not valid UTF-8. The sample is now decoded with `replace`, as JDBC `getString` does; the
  data read itself is unchanged and still strict. This was the cause of the intermittent
  `data_dirty_2`, which now samples the whole table so that it always covers this case.
  All five `c3` scenarios pass on SynxDB4, `data_dirty_2` three times in a row.
- **2026-12-24** — python job: conversion with the 3694-row schema-table map takes under a
  second per sample script instead of minutes. Every line was matched against two regexes
  per map row, more than the cache of `re` holds, so they were compiled again for each
  line. Rows whose name does not occur in the line are now skipped; the output is the same.
  The corpus regression takes 3 seconds and runs by default; `V2H_CORPUS` is gone.
- **2026-12-24** — python job: `<anything>::timestamp + n` / `- n` is converted to an
  interval. The rule used to require the variable `ARG_OPTIME_ISO`, converted only the last
  one on a line, and cut off a fraction of a day. This was the only unconverted form of the
  open gaps that the customer samples use. `timestamp column + n`, `hour()`, varchar =
  number, `::datetime` and CREATE TABLE LIKE do not occur in them and stay listed as `gap`.
- **2026-12-24** — python job: added rules for `hour()` (as for `minute()`: a text argument
  needs a cast) and `::datetime`. Not used by the customer samples; added on request.
  Without a rule remain `timestamp column + n`, varchar = number and CREATE TABLE LIKE.
- **2026-12-24** — `separate-gpfdist` is tested: `separate_gpfdist` in the `c2` group of
  `e2e_m11.py` (cases 6_1 and 6_2 of the Java `run_e2e_data_test_diff_parameters.sh`, plus
  select-fetch, a data split, a gpfdist that serves the data directory itself, and a wrong
  path, which must fail), and the URL in the default suite. No product change was needed.
  Case 6_3, behind nginx, is not ported.
- **2026-12-24** — `timestampdiff_ss` on the test target was replaced: it no longer changes
  dates before 2000, and returns bigint, as seconds since 1900 do not fit an integer. It
  equals Vertica `DATEDIFF` on 804 pairs of timestamps from 1900 to 2100 for all 7 units.
  `e2e_python_sql.py` needs this version. The function is not part of this repository.
- **2026-12-24** — the `::numeric(10,2)` rule keeps adding `::text`: the customer needs it.
  As text, `max` / `min`, ORDER BY and comparisons give wrong results without an error, so
  `conversion_check.txt` now lists them ("Number sorted or compared as text"). Report only.
  Not followed: ORDER BY with a column number, and tables written by another SQL string.
- **2026-12-28** — python job: `e2e_python_sql.py` also runs 117 SQL forms taken from
  earlier migrations: 50 pass and 67 are marked as known gaps (22 need a function on the
  target, 23 a conversion rule, 13 depend on a column type, 8 need orafce or a native
  rewrite, 1 differs between the engines). `sum(varchar)` does not fail but
  returns a wrong value: null as soon as one input is null. No product
  change.
- **2026-12-28** — functions were added to the test target (`sql/vertica_compat_functions.sql`), which
  closes 22 of these gaps: `timestampadd`, `avg(varchar)`, and more argument types for
  `to_char`, `trunc`, `nvl`, `nvl2`, `instr` and `isutf8`. `sum(varchar)` was corrected: it
  skips nulls. About 11,800 values equal the result on Vertica. `e2e_python_sql.py` needs these
  functions. New known gap: the older `instr` with four arguments returns a position that is
  too high when the start is above 1.
- **2026-12-28** — CI: `.github/workflows/tests.yml` runs `pytest` on every pull request, with
  a PostgreSQL 14 server for `tests/test_compat_functions.py` (498 results recorded on
  Vertica). The `e2e_*` tests need the real databases and are not part of CI: run them before
  every pull request that fixes or adds something.
- **2026-12-28** — python job: `regexp_replace` is converted to the native function, also with
  a function call as first argument, nested, or without spaces (not in Java, which left these
  to orafce). It is done in `converter.py` after the rules, as a rule cannot match nested
  parentheses. A possessive quantifier at the end of a pattern (`0*+`) becomes a plain one.
  Still left to orafce: a start position, a single occurrence, modifiers. Four lines of the
  customer sample's `.expect` files changed from `oracle.regexp_replace` to the native form.
  Known differences: on the target a dot also matches a line break, and `\b` is not a word
  boundary; `conversion_check.txt` lists `\b`.
- **2026-12-28** — `instr` with four arguments was corrected on the test target and in
  `sql/vertica_compat_functions.sql`: wrong for a start above 1, a negative start, overlapping
  matches and from the third match on. 3,675 calls equal Vertica, except backward searches for
  a repeated multi-byte character, where Vertica itself skips matches
  (`instr('中中中中','中',-1,2)` is 2 there, 3 here).
- **2026-12-28** — python job: more forms are converted (not in Java). In `v2h.json`: `hh` in a
  date format is `hh24` (on Vertica it is the 24-hour clock; `to_char` gave a wrong hour
  without an error); days added to any `to_timestamp(...)`; `day()`, `month()`, `year()`; all
  units of `timestampadd`; `to_date(x,'yyyymm')` with a longer `x`; an alias in single quotes;
  `median() over`; `analyze_statistics` of a table; every use of the variable `verticasql`.
  In `converter.py`: `::int`, `as integer` and the other integer types become `bigint`, except
  for a boolean, which the target can cast only to `int`; `number` without a precision becomes
  `numeric(38,0)`, as on Vertica. One line of the customer sample's `.expect` files changed.
  `vt_median` on the test target counts nulls, so the rule filters them out.
- **2026-12-28** — python job: `sqlprocess/structural.py` converts forms that need matching
  parentheses or the clauses of the query (not in Java): `max` / `min` of a comparison
  (`bool_or` / `bool_and`), `grouping_id()` without arguments, a constant in GROUP BY, the
  missing GROUP BY of `strcat ... over (partition by ...)`, the column name of `strsplit`,
  `(timestamp - timestamp) second` with any arguments, and MERGE.
  MERGE becomes UPDATE; INSERT ... WHERE NOT EXISTS in one string. Left alone and listed in
  `conversion_check.txt`: extra conditions, DELETE, an update of a join column, a source that
  reads the target. Known difference: Vertica fails if two source rows match one target row,
  the UPDATE takes one of them.
  Four lines per `.expect` file of the customer sample changed (`strsplit` gets `as <column>`).
- **2026-12-28** — `vt_median` was corrected on the test target and added to
  `sql/vertica_compat_functions.sql`: it counted nulls.
- **2026-12-28** — python job: `null as x` no longer always becomes `null::varchar as x`. It
  stays without a type as a column of a single `INSERT ... SELECT`, and in a UNION where another
  query has a value in that column. The rule moved from `v2h.json` to `sqlprocess/structural.py`:
  a `v2h.json` that still has it converts as before.
- **2026-12-28** — `CREATE TABLE b LIKE a` becomes `(like a including defaults including
  storage)`: columns, NOT NULL, defaults, storage options and distribution, no keys. Known
  difference: Vertica also copies the partitioning, the target creates a table without partitions.
- **2026-12-28** — `conversion_check.txt` lists types that the target does not mix (varchar with
  number, timestamp + number, number || number, a number as a condition), for columns whose type is
  known from a CREATE TABLE in the script or from `column-datatype-file`. A column name with
  different types in the script is not judged. Nothing is converted: an implicit cast would change
  the whole database.
- **2026-12-28** — performance of the converted SQL, one million generated rows on the test target
  (8 segments; best of 3; reading the column alone takes 19 ms):

  | Expression | ms | Compared with | ms |
  |---|---|---|---|
  | `pg_catalog.replace(s,'-','')` | 30 | `pg_catalog.regexp_replace(s,'-','','g')` | 108 |
  | `timestampadd('ss',30,a)` | 16 | `a + 30 * interval '1 second'` | 15 |
  | `timestampadd('month',1,a)` | 30 | `a + interval '1 month'` | 13 |
  | `timestampdiff_ss('ss',a,b)` | 175 | the same in plain SQL | 52 |
  | `instr(s,'a',1,1)` | 155 | version before 2026-12-28 | 126 |
  | `instr(s,'a',-1)` | 220 | the same call, version before 2026-12-28 | 81 |
  | `vt_median(n)`, 5000 groups | 149 | version before 2026-12-28 | 121 |
  | `sum(t)` of a text column, 5000 groups | 299 | `sum(t::numeric)` | 56 |

  The SQL functions cost about as much as the plain expression, the PL/pgSQL ones more. The old
  `instr` and `vt_median` were faster but wrong. orafce was not measured.
- **2026-12-28** — `conversion_check.txt` lists temporary tables without a distribution key. With a
  column list the target takes the first column: two million rows with one date there were all on
  one of 8 segments. Compared with a table distributed by the join column, a join took 685 instead
  of 289 ms and a GROUP BY 538 instead of 157 ms (distributed at random: 350 and 231 ms).
- **2026-12-29** — `timestampdiff_ss` is one SQL expression now, about three times as fast as the
  PL/pgSQL version, and is part of `sql/vertica_compat_functions.sql`.
- **2026-12-29** — data job: a port that a finished gpfdist used is free again at once, as in Java
  (`SO_REUSEADDR`). Before, it counted as in use for a minute (TIME_WAIT), so a job failed with
  "FAIL, find available port" after about 100 loads in a minute.
- **2026-12-29** — `matrix` in `e2e_m11.py` ports `run_e2e_data_test_diff_parameters.sh`: 11
  configurations (way, COPY, encoding, replacing 0x00 / 0x01, separate gpfdist, HDFS) for each of
  the 12 scripts. It checks in every data job that the configuration is in effect, and in the log
  that the load took that path. It found the port error above. Case 6_3, behind nginx, is not
  ported; it is commented out in the Java script too.
