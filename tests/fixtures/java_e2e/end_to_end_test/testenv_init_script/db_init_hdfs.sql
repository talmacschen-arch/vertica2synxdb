CREATE OR REPLACE FUNCTION read_parquet_from_oss() RETURNS record AS
	'$libdir/gpossext.so', 'parquet_file_import_formatter' LANGUAGE C STABLE;

CREATE OR REPLACE FUNCTION write_parquet_to_oss(record) RETURNS bytea AS
'$libdir/gpossext.so', 'parquet_file_export_formatter' LANGUAGE C STABLE;
