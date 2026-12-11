# Java e2e test assets (verbatim archive)

A faithful, one-for-one archive of the original Java `vertica2hashdata` tool's
end-to-end test suite — every test case and every piece of test data — brought
in so the Python port can be validated against the exact same oracles.

Mirrors `command_line_tool/` from the Java repo:

- `end_to_end_test/` — the full e2e tree (driver `*.sh`, scenario inputs,
  `*.expect` outputs, `testenv_init_script/*.sql`, `config_file_for_test/`,
  `sample/`). The Java repo's `tmp/` and `log/` run-output directories are **not**
  copied (they are generated artifacts, not test data).
- `config/` — the test config the `*.sh` reference as `../config/` (main config,
  rules `v2h.json`, the schema-table-map CSVs, `columns_list_inhouse.txt`).

## Redaction

The only change from the originals: **database passwords are redacted.** In every
config JSON (`config/v2h-1.0.0.json`, `config_file_for_test/v2h-1.0.0.template.json`)
each `dest-pwd` / `source-pwd` / `metadb-pwd` is set to `REDACTED` and
`password-encrypted` to `false`. Publishing real credentials to a public repo is
a security risk independent of whether the data itself is sensitive; the offline
conversions these tests exercise never connect to a database, so the values are
unused. Everything else — scripts, DDL, CSVs, `.expect` — is verbatim.

## What runs against these fixtures today

| Asset group | Covered by | Status |
|---|---|---|
| `test_scenario_scripts/python_script/**` | `tests/test_python_corpus.py` (also committed under `fixtures/python_corpus/`) | ✅ 12 modes, byte-exact (opt-in `V2H_CORPUS=1`) |
| `test_scenario_scripts/input-model-offline/**` | `tests/test_offline_model_corpus.py` | ✅ 7 variants, byte-exact (default suite) |
| `testenv_init_script/**`, `output-data-online/**`, `output-model-online/**`, online `*.sh` | — | ⏳ need a live Vertica + SynxDB; rewritten as Python tests at **M11** |

The online driver `*.sh` are kept as the reference for the M11 live-environment
rewrite.
