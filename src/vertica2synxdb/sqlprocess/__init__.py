"""SQL rewrite engine, ported from com.hashdata.vt2hd.migrate.sqlprocess.

This package is the config/regex-driven statement-rewriting engine (the
"conversion rules"): it turns Vertica SQL text into SynxDB/postgres SQL text by
applying the JSON rule arrays carried on JobContext. It has **no** dependency on
a live database or on the DDL object model.

Boundary (kept out of M5 on purpose, to keep this engine pure and testable):
  - ``SQLConverter.doParse`` / ``doNativeConversion`` need the DDL model
    (``migrate.schema.ddl.*``) -> ported in M6.
  - the ``doPython*`` / ``doExtraDropPartition*`` converters belong to the
    application-python migration -> ported in M9.
  - ``SQLExecutor`` is DB-execution glue (needs a live connection and the
    schema-meta model) -> ported with M6/M7.
"""
