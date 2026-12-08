# Porting plan: vertica2hashdata (Java) → vertica2synxdb (Python)

Reference implementation: the Java tool `vertica2hashdata/command_line_tool`
(~14.3k LOC, 56 files, Java 8). The web service (Spring Boot + bundled React
frontend) is a thin REST wrapper and is **out of scope for now**.

The port proceeds **leaf-first** (modules with fewest dependencies first), each
phase validated before the next. "Done" means: ported **and** its tests pass.

## Milestones (dependency order)

| Milestone | Scope | Java sources | Status |
|-----------|-------|--------------|--------|
| M0 | Project scaffold, plan, tooling, repo | — | ✅ done |
| M1 | `utility/` leaf helpers + regex compat layer | StringUtility, DateUtility, DataUtility, SecurityUtility, (java_regex: new compat layer) | ✅ done |
| M2 | remaining utilities + logging/file/process | LogUtility, FileUtility, FileWriterUtil, ProcessUtility, CheckUtility, MessageUtility | ⬜ todo |
| M3 | common + context + CLI args | common/{Job,JobType,JobRunInfo}, JobContext, CmdLineArgs | ⬜ todo |
| M4 | connection + system db | connection/ConnectionPool, sysdb/SYSDBCenter | ⬜ todo |
| M5 | SQL process (regex engine, 135 rules) | sqlprocess/{SQLConverter, SQLExecutor, SQLScriptReader} | ⬜ todo |
| M6 | schema migration + DDL model | migrate/schema/** (SchemaMigrationJob, meta/*, ddl/*) | ⬜ todo |
| M7 | data migration + gpfdist/vsql/COPY/HDFS | migrate/data/DataMigrationJob, perf/* | ⬜ todo |
| M8 | data comparison | migrate/compare/DataComparisonJob | ⬜ todo |
| M9 | application (python) migration | migrate/application/python/ApplicationPythonMigrationJob | ⬜ todo |
| M10 | remaining jobs + entrypoint | query/QueryJob, transfer/TransferJob, testdata/*, Vertica2Hashdata (main) | ⬜ todo |
| M11 | e2e validation against original scenario corpus | end_to_end_test/** | ⬜ todo |

Acceptance for every milestone: ported **and** its tests pass; M4+ that touch a
live DB also need a smoke run against a real Vertica/SynxDB before being called
done (a green unit test that seeds its own state does not prove wiring).

## Known risk areas (verify with real data, do not assume)

1. **Vertica driver parity** — `vertica-python` vs the Vertica JDBC driver. Type
   mapping, fetch behaviour, dirty data / `0x00` / invalid UTF-8
   (`unicode_error` option), NUMERIC/FLOAT/TIMESTAMPTZ precision
   (`binary_transfer`). Fallback: reuse the `vsql` binary (select-vsql mode),
   which needs no native Python Vertica driver.
2. **opengauss target** — Java uses `org.opengauss.Driver`; Python has no equally
   mature driver. Confirm whether opengauss targets are still in use before
   porting that path; psycopg may or may not work against opengauss.
3. **H2 system db** — Java-only embedded DB. Replace with sqlite (embedded) or
   postgres for the Python port; config already supports postgres/opengauss as
   the system db.
4. **Regex rules** — 135 rules in config. Java `replaceAll` uses `$1` group refs
   and Java regex syntax; Python `re` uses `\1` / `\g<1>`. Handled by the
   `java_regex` compat layer (Phase 1), validated against the ported
   `DataUtilityTest` regex cases. Each production rule must still be regression-
   tested against the original `.expect` corpus (Phase 11).

## Conventions for this port

- Each Python module's docstring names the Java class it is ported from.
- `java_regex` centralises every Java→Python regex/replacement difference; no
  module should hand-translate `$1`→`\1` itself.
- Tests live in `tests/` and are the correctness oracle; where the Java project
  had a JUnit test, port it to pytest with the same assertions.
- snake_case for functions/vars (Python convention) while keeping the Java class
  name discoverable via the docstring.
