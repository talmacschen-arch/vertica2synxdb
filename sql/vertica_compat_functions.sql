-- Vertica functions that converted SQL calls and SynxDB4 does not have, or not for these types.
-- Install in the target database:
--   psql -d <database> -v ON_ERROR_STOP=1 -f sql/vertica_compat_functions.sql
-- Tested against results recorded on Vertica: tests/test_compat_functions.py

BEGIN;
SET LOCAL search_path = public;

-- sum(text): a null is skipped, and the sum is null only if every value is null.
CREATE OR REPLACE FUNCTION public.textsum_helper(numeric, text) RETURNS numeric
 LANGUAGE sql IMMUTABLE AS $$ select case when $2 is null then $1 else coalesce($1, 0) + $2::numeric end $$;
CREATE OR REPLACE AGGREGATE public.sum(text) (SFUNC = public.textsum_helper, STYPE = numeric);

CREATE OR REPLACE FUNCTION public.textavg_helper(numeric[], text) RETURNS numeric[]
 LANGUAGE sql IMMUTABLE AS $$ select case when $2 is null then $1 else array[$1[1] + $2::numeric, $1[2] + 1] end $$;
CREATE OR REPLACE FUNCTION public.textavg_final(numeric[]) RETURNS numeric
 LANGUAGE sql IMMUTABLE AS $$ select $1[1] / nullif($1[2], 0) $$;
CREATE OR REPLACE AGGREGATE public.avg(text) (SFUNC = public.textavg_helper, STYPE = numeric[], FINALFUNC = public.textavg_final, INITCOND = '{0,0}');

-- Converted SQL uses it for median(...) over (...). Nulls do not count.
CREATE OR REPLACE FUNCTION public._final_median(numeric[]) RETURNS numeric LANGUAGE sql IMMUTABLE AS $$
 select avg(val) from (
   select val from unnest($1) val where val is not null order by 1
   limit 2 - cardinality(array_remove($1, null)) % 2
   offset greatest((cardinality(array_remove($1, null)) - 1) / 2, 0)
 ) middle $$;
CREATE OR REPLACE AGGREGATE public.vt_median(numeric) (SFUNC = array_append, STYPE = numeric[], FINALFUNC = public._final_median, INITCOND = '{}');

-- to_char(value) without a format
CREATE OR REPLACE FUNCTION public.to_char(timestamp) RETURNS varchar LANGUAGE sql STABLE AS $$ select $1::varchar $$;
CREATE OR REPLACE FUNCTION public.to_char(timestamptz) RETURNS varchar LANGUAGE sql STABLE AS $$ select $1::varchar $$;
CREATE OR REPLACE FUNCTION public.to_char(date) RETURNS varchar LANGUAGE sql STABLE AS $$ select $1::varchar $$;
CREATE OR REPLACE FUNCTION public.to_char(integer) RETURNS varchar LANGUAGE sql IMMUTABLE AS $$ select $1::varchar $$;
CREATE OR REPLACE FUNCTION public.to_char(bigint) RETURNS varchar LANGUAGE sql IMMUTABLE AS $$ select $1::varchar $$;
CREATE OR REPLACE FUNCTION public.to_char(numeric) RETURNS varchar LANGUAGE sql IMMUTABLE AS $$ select $1::varchar $$;
-- 15 significant digits, as Vertica
CREATE OR REPLACE FUNCTION public.to_char(double precision) RETURNS varchar LANGUAGE sql IMMUTABLE SET extra_float_digits = 0 AS $$ select $1::varchar $$;

-- Text in a UTF8 database is always valid.
CREATE OR REPLACE FUNCTION public.isutf8(text) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$ select case when $1 is not null then true end $$;

-- As Vertica, this cuts the exact binary value: 4.35 is stored as 4.3499999999999996, so
-- trunc(4.35, 2) is 4.34. A cast to numeric rounds to 15 digits first and would give 4.35.
CREATE OR REPLACE FUNCTION public.trunc(val double precision, digits integer) RETURNS double precision
 LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE
  a double precision := abs(val);
  f double precision;
  hi bigint;
  r numeric;
BEGIN
  IF val = 'NaN' OR a >= 9e18 THEN
    RETURN val;
  END IF;
  r := pg_catalog.trunc(a)::bigint;
  IF digits < 0 THEN
    r := pg_catalog.trunc(r, digits);
  ELSE
    f := (a - pg_catalog.trunc(a)) * 4294967296;
    hi := pg_catalog.trunc(f)::bigint;
    r := r + div((hi::numeric * 4294967296 + pg_catalog.trunc((f - hi) * 4294967296)::bigint)
                 * 10::numeric ^ digits, 18446744073709551616) * ('1e-' || digits)::numeric;
  END IF;
  RETURN sign(val) * r::double precision;
END
$$;
-- Without these two an integer argument would use the function above and lose digits.
CREATE OR REPLACE FUNCTION public.trunc(bigint, integer) RETURNS numeric LANGUAGE sql IMMUTABLE AS $$ select pg_catalog.trunc($1::numeric, $2) $$;
CREATE OR REPLACE FUNCTION public.trunc(integer, integer) RETURNS numeric LANGUAGE sql IMMUTABLE AS $$ select pg_catalog.trunc($1::numeric, $2) $$;
CREATE OR REPLACE FUNCTION public.trunc(timestamp) RETURNS timestamp LANGUAGE sql IMMUTABLE AS $$ select date_trunc('day', $1) $$;
CREATE OR REPLACE FUNCTION public.trunc(timestamptz) RETURNS timestamptz LANGUAGE sql STABLE AS $$ select date_trunc('day', $1) $$;
CREATE OR REPLACE FUNCTION public.trunc(date) RETURNS timestamp LANGUAGE sql IMMUTABLE AS $$ select $1::timestamp $$;

CREATE OR REPLACE FUNCTION public.nvl(timestamp, timestamp) RETURNS timestamp LANGUAGE sql IMMUTABLE AS $$ select coalesce($1, $2) $$;
CREATE OR REPLACE FUNCTION public.nvl(timestamptz, timestamptz) RETURNS timestamptz LANGUAGE sql IMMUTABLE AS $$ select coalesce($1, $2) $$;
CREATE OR REPLACE FUNCTION public.nvl(date, date) RETURNS date LANGUAGE sql IMMUTABLE AS $$ select coalesce($1, $2) $$;
CREATE OR REPLACE FUNCTION public.nvl2(anyelement, anycompatible, anycompatible) RETURNS anycompatible LANGUAGE sql IMMUTABLE AS $$ select case when $1 is not null then $2 else $3 end $$;

CREATE OR REPLACE FUNCTION public.instr(text, text) RETURNS integer LANGUAGE sql IMMUTABLE AS $$ select strpos($1, $2) $$;
-- A negative start counts from the end and searches backwards; the match must end there or before.
-- Matches may overlap.
CREATE OR REPLACE FUNCTION public.instr(p_str varchar, p_substr varchar, p_start integer, p_occurrence integer) RETURNS integer
 LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE
  pos integer;
  found_at integer;
  remaining integer := p_occurrence;
BEGIN
  IF p_start = 0 THEN
    RAISE EXCEPTION 'Start position cannot be 0';
  ELSIF p_occurrence < 1 THEN
    RAISE EXCEPTION 'Occurrence number must be > 0';
  ELSIF p_start > 0 THEN
    pos := p_start;
    WHILE pos <= length(p_str) + 1 LOOP
      found_at := strpos(substr(p_str, pos), p_substr);
      IF found_at = 0 THEN
        RETURN 0;
      END IF;
      pos := pos + found_at;
      remaining := remaining - 1;
      IF remaining = 0 THEN
        RETURN pos - 1;
      END IF;
    END LOOP;
    RETURN 0;
  END IF;
  FOR pos IN REVERSE length(p_str) + p_start + 1 - greatest(length(p_substr) - 1, 0) .. 1 LOOP
    IF substr(p_str, pos, length(p_substr)) = p_substr THEN
      remaining := remaining - 1;
      IF remaining = 0 THEN
        RETURN pos;
      END IF;
    END IF;
  END LOOP;
  RETURN 0;
END
$$;
CREATE OR REPLACE FUNCTION public.instr(str text, sub text, start integer) RETURNS integer LANGUAGE sql IMMUTABLE AS $$ select public.instr($1::varchar, $2::varchar, $3, 1) $$;

-- datediff: the number of unit boundaries between two times; weeks start on Sunday. One SQL
-- expression, which the target puts into the query: about three times as fast as PL/pgSQL.
-- An unknown unit fails: its text is cast to a number.
CREATE OR REPLACE FUNCTION public.timestampdiff_ss(units varchar, start_t timestamp, end_t timestamp) RETURNS bigint LANGUAGE sql IMMUTABLE AS $$
 select case
  when $1 is null then null
  when lower($1) in ('second', 'ss', 's') then extract(epoch from date_trunc('second', $3) - date_trunc('second', $2))::bigint
  when lower($1) in ('minute', 'mi', 'n') then (extract(epoch from date_trunc('minute', $3) - date_trunc('minute', $2)) / 60)::bigint
  when lower($1) in ('hour', 'hh') then (extract(epoch from date_trunc('hour', $3) - date_trunc('hour', $2)) / 3600)::bigint
  when lower($1) in ('day', 'dd', 'd') then ($3::date - $2::date)::bigint
  when lower($1) in ('week', 'wk', 'ww') then ((date_trunc('week', $3 + interval '1 day')::date - date_trunc('week', $2 + interval '1 day')::date) / 7)::bigint
  when lower($1) in ('month', 'mm', 'm') then ((date_part('year', $3) - date_part('year', $2)) * 12 + date_part('month', $3) - date_part('month', $2))::bigint
  when lower($1) in ('year', 'yyyy', 'yy') then (date_part('year', $3) - date_part('year', $2))::bigint
  else ('timestampdiff_ss: unsupported unit ' || $1)::bigint
 end $$;
CREATE OR REPLACE FUNCTION public.timestampdiff_ss(units varchar, start_t timestamptz, end_t timestamptz) RETURNS bigint LANGUAGE sql STABLE AS $$ select public.timestampdiff_ss($1, $2::timestamp, $3::timestamp) $$;

-- An unknown date part fails: its text is cast to an integer.
-- Months are added as in Vertica: from the last day of a month to the last day of a month.
CREATE OR REPLACE FUNCTION public.vt_add_months(timestamp, bigint) RETURNS timestamp LANGUAGE sql IMMUTABLE AS $$
 select case when extract(day from $1 + interval '1 day') = 1
   then date_trunc('month', $1) + ($2 + 1) * interval '1 month' - interval '1 day' + ($1 - date_trunc('day', $1))
   else $1 + $2 * interval '1 month' end $$;
CREATE OR REPLACE FUNCTION public.vt_add_months(timestamptz, bigint) RETURNS timestamptz LANGUAGE sql STABLE AS $$
 select case when extract(day from $1 + interval '1 day') = 1
   then date_trunc('month', $1) + ($2 + 1) * interval '1 month' - interval '1 day' + ($1 - date_trunc('day', $1))
   else $1 + $2 * interval '1 month' end $$;
CREATE OR REPLACE FUNCTION public.timestampadd(text, bigint, timestamp) RETURNS timestamp LANGUAGE sql IMMUTABLE AS $$
 select case lower($1)
   when 'year' then public.vt_add_months($3, $2 * 12)
   when 'yy' then public.vt_add_months($3, $2 * 12)
   when 'yyyy' then public.vt_add_months($3, $2 * 12)
   when 'quarter' then public.vt_add_months($3, $2 * 3)
   when 'qq' then public.vt_add_months($3, $2 * 3)
   when 'q' then public.vt_add_months($3, $2 * 3)
   when 'month' then public.vt_add_months($3, $2)
   when 'mm' then public.vt_add_months($3, $2)
   when 'm' then public.vt_add_months($3, $2)
   when 'week' then $3 + $2 * interval '7 days'
   when 'wk' then $3 + $2 * interval '7 days'
   when 'ww' then $3 + $2 * interval '7 days'
   when 'day' then $3 + $2 * interval '1 day'
   when 'dd' then $3 + $2 * interval '1 day'
   when 'd' then $3 + $2 * interval '1 day'
   when 'dayofyear' then $3 + $2 * interval '1 day'
   when 'dy' then $3 + $2 * interval '1 day'
   when 'y' then $3 + $2 * interval '1 day'
   when 'hour' then $3 + $2 * interval '1 hour'
   when 'hh' then $3 + $2 * interval '1 hour'
   when 'minute' then $3 + $2 * interval '1 minute'
   when 'mi' then $3 + $2 * interval '1 minute'
   when 'n' then $3 + $2 * interval '1 minute'
   when 'second' then $3 + $2 * interval '1 second'
   when 'ss' then $3 + $2 * interval '1 second'
   when 's' then $3 + $2 * interval '1 second'
   when 'millisecond' then $3 + $2 * interval '1 millisecond'
   when 'ms' then $3 + $2 * interval '1 millisecond'
   when 'microsecond' then $3 + $2 * interval '1 microsecond'
   when 'mcs' then $3 + $2 * interval '1 microsecond'
   when 'us' then $3 + $2 * interval '1 microsecond'
   else $3 + ('Unsupported date part: ' || $1)::integer * interval '1 day' end $$;
CREATE OR REPLACE FUNCTION public.timestampadd(text, bigint, timestamptz) RETURNS timestamptz LANGUAGE sql STABLE AS $$
 select case lower($1)
   when 'year' then public.vt_add_months($3, $2 * 12)
   when 'yy' then public.vt_add_months($3, $2 * 12)
   when 'yyyy' then public.vt_add_months($3, $2 * 12)
   when 'quarter' then public.vt_add_months($3, $2 * 3)
   when 'qq' then public.vt_add_months($3, $2 * 3)
   when 'q' then public.vt_add_months($3, $2 * 3)
   when 'month' then public.vt_add_months($3, $2)
   when 'mm' then public.vt_add_months($3, $2)
   when 'm' then public.vt_add_months($3, $2)
   when 'week' then $3 + $2 * interval '7 days'
   when 'wk' then $3 + $2 * interval '7 days'
   when 'ww' then $3 + $2 * interval '7 days'
   when 'day' then $3 + $2 * interval '1 day'
   when 'dd' then $3 + $2 * interval '1 day'
   when 'd' then $3 + $2 * interval '1 day'
   when 'dayofyear' then $3 + $2 * interval '1 day'
   when 'dy' then $3 + $2 * interval '1 day'
   when 'y' then $3 + $2 * interval '1 day'
   when 'hour' then $3 + $2 * interval '1 hour'
   when 'hh' then $3 + $2 * interval '1 hour'
   when 'minute' then $3 + $2 * interval '1 minute'
   when 'mi' then $3 + $2 * interval '1 minute'
   when 'n' then $3 + $2 * interval '1 minute'
   when 'second' then $3 + $2 * interval '1 second'
   when 'ss' then $3 + $2 * interval '1 second'
   when 's' then $3 + $2 * interval '1 second'
   when 'millisecond' then $3 + $2 * interval '1 millisecond'
   when 'ms' then $3 + $2 * interval '1 millisecond'
   when 'microsecond' then $3 + $2 * interval '1 microsecond'
   when 'mcs' then $3 + $2 * interval '1 microsecond'
   when 'us' then $3 + $2 * interval '1 microsecond'
   else $3 + ('Unsupported date part: ' || $1)::integer * interval '1 day' end $$;
CREATE OR REPLACE FUNCTION public.timestampadd(text, bigint, date) RETURNS timestamp LANGUAGE sql IMMUTABLE AS $$
 select public.timestampadd($1, $2, $3::timestamp) $$;

COMMIT;
