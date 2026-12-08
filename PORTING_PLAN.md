# Porting plan & progress — vertica2hashdata (Java) → vertica2synxdb (Python)

> **This is a living document.** It is the single source of truth for the port's
> milestone breakdown and progress. **Whenever a milestone's status changes, this
> file is updated in the same commit** (status table + the milestone's detail +
> the Progress log at the bottom).

Reference implementation: the Java tool `vertica2hashdata/command_line_tool`
(~14.3k LOC, 56 files, Java 8). The web service (Spring Boot + bundled React
frontend) is a thin REST wrapper and is **out of scope for now** (see §Scope).

Status legend: ✅ done &nbsp;·&nbsp; 🔵 in progress &nbsp;·&nbsp; ⬜ todo &nbsp;·&nbsp; ⛔ blocked

**Overall progress: 2 / 12 milestones done (M0, M1).**

---

## Milestone summary

| Milestone | Scope | Status | Done on | Commit |
|-----------|-------|--------|---------|--------|
| M0 | Project scaffold, plan, tooling, repo | ✅ | 2026-12-08 | `c4040d1` |
| M1 | `utility/` leaf helpers + regex compat layer | ✅ | 2026-12-08 | `c4040d1` |
| M2 | remaining utilities (logging/file/process) | ⬜ | — | — |
| M3 | common + context + CLI args | ⬜ | — | — |
| M4 | connection + system db | ⬜ | — | — |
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

### M2 — Remaining utilities (logging / file / process) ⬜
- **Goal:** port the IO/runtime helpers the job modules depend on.
- **Java sources:** `LogUtility`, `FileUtility`, `FileWriterUtil`,
  `ProcessUtility`, `CheckUtility`, `MessageUtility`.
- **Deliverables:** full `log_utility` (per-job run/summary log files from
  context), `file_utility`, `process_utility` (subprocess wrapper used by
  gpfdist/vsql), etc. + tests.
- **Acceptance:** log files written in the same layout as Java; subprocess
  wrapper runs a trivial command; unit tests pass.

### M3 — Common + context + CLI args ⬜
- **Goal:** the central config object and the command-line surface.
- **Java sources:** `common/{Job, JobType, JobRunInfo}`, `JobContext` (1061),
  `CmdLineArgs` (2225).
- **Deliverables:** `context.py`, `cli.py`, `common/`. argparse/click-based CLI.
- **Acceptance:** every Java CLI option parses to the same context fields;
  config JSON (`v2h.json`) is read identically; option-parsing unit tests pass.

### M4 — Connection + system db ⬜ (first live-DB milestone)
- **Goal:** connect to source/target/system DBs.
- **Java sources:** `connection/ConnectionPool`, `sysdb/SYSDBCenter`.
- **Deliverables:** `connection.py` (vertica-python for source, psycopg2 for
  SynxDB target), `sysdb.py` (job tracking). **Decision to land here:** replace
  H2 system db with sqlite or postgres.
- **Acceptance:** real connect to a live Vertica and a live SynxDB; a job row is
  written to and read from the system db. (See Risk register #1–#3.)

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
   that path. *Decide by M4.*
3. **H2 system db** — Java-only embedded DB; replace with sqlite/postgres.
   *Land in M4.*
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
  Plan relabelled to milestone numbering (`55c3795`).
