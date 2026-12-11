"""Ported from DataUtilityTest.java (test_regex_rule, test_regex_rule_3).

The Java test's ``test_regex_body(input, from, to)`` does
``input.replaceAll(from, to)``; its Python equivalent is
``java_regex.replace_all(input, from, to)``. These cases exercise the
``$n`` -> ``\\g<n>`` replacement translation and Java-syntax patterns.
"""

from vertica2synxdb.utility import java_regex as jr


def body(inp, frm, to):
    return jr.replace_all(inp, frm, to)


def test_convert_replacement_basic():
    assert jr.convert_replacement("string_agg($1, '$2') over") == "string_agg(\\g<1>, '\\g<2>') over"
    assert jr.convert_replacement("$1csap661.$3$4") == "\\g<1>csap661.\\g<3>\\g<4>"
    assert jr.convert_replacement("--$1") == "--\\g<1>"


def test_strcat_using():
    inp = ("strcat(file_nm using parameters separator = ';') over "
           "(partition by rlt_wrkfm_id order by upload_time asc) as file_nm")
    frm = r"strcat\s*\((\w+)\s+using\s+parameters\s+separator\s+=\s+'(.)'\)\s*over"
    to = "string_agg($1, '$2') over"
    expect = ("string_agg(file_nm, ';') over "
              "(partition by rlt_wrkfm_id order by upload_time asc) as file_nm")
    assert body(inp, frm, to) == expect


def test_drop_partition():
    frm = r"(.*)drop_partition\s*\(\s*([^,]+),\s*([^']+)\s*\)"
    to = "$1 drop_partition($2, '$3')"

    inp = "verticasql.append('''select drop_partition('csapdw.abcefg' , %(ARG_OPTIME)s) '''% vars())"
    expect = "verticasql.append('''select  drop_partition('csapdw.abcefg' , '%(ARG_OPTIME)s') '''% vars())"
    assert body(inp, frm, to) == expect

    # no match -> unchanged
    inp2 = "verticasql.append('''select drop_partition('csapdw.abcefg' , '%(ARG_OPTIME)s)' '''% vars())"
    assert body(inp2, frm, to) == inp2


def test_strip_question_marks():
    inp = "verticasql.append(''' select special_flag in (0,2) --20170804???''' % vars())"
    frm = r"--([^\?]+)(\?+)"
    to = "--$1"
    expect = "verticasql.append(''' select special_flag in (0,2) --20170804''' % vars())"
    assert body(inp, frm, to) == expect


def test_regexp_replace_2arg():
    inp = "substr(regexp_replace(b.xx, '-| |:'), 1, 10) = '%(ARG_OPTIME_HOUR)s'"
    frm = r"(?i)regexp_replace\s*\(([\w\.]+\s*),\s*('[^']+'\s*)\)"
    to = "oracle.regexp_replace($1, $2, '')"
    expect = "substr(oracle.regexp_replace(b.xx, '-| |:', ''), 1, 10) = '%(ARG_OPTIME_HOUR)s'"
    assert body(inp, frm, to) == expect


def test_round_numeric():
    inp = "select round(a.agent_no2/a.agent_bo2*100,2.0)::numeric(20,2))"
    frm = r"round([^/]+)/"
    to = "round$1::numeric/"
    expect = "select round(a.agent_no2::numeric/a.agent_bo2*100,2.0)::numeric(20,2))"
    assert body(inp, frm, to) == expect


def test_schema_rename_middle():
    frm = r"(?i)([^\w]+)(csapdws)\.(tb_dws_ct_vona_call_day)([^\w]+)"
    to = "$1csap661.$3$4"
    assert body(" csapdws.tb_dws_ct_vona_call_day ", frm, to) == " csap661.tb_dws_ct_vona_call_day "
    # must not match when the table name has a suffix
    assert body(" csapdws.tb_dws_ct_vona_call_dayxxx ", frm, to) == " csapdws.tb_dws_ct_vona_call_dayxxx "


def test_schema_rename_end_anchor():
    frm = r"(?i)([^\w]+)(csapdws)\.(tb_dws_ct_vona_call_day)$"
    to = "$1csap661.$3"
    assert body(" csapdws.tb_dws_ct_vona_call_day", frm, to) == " csap661.tb_dws_ct_vona_call_day"
    assert body(" csapdws.tb_dws_ct_vona_call_dayxxx", frm, to) == " csapdws.tb_dws_ct_vona_call_dayxxx"


def test_regexp_replace_plain_text_rule():
    frm = r"(?i)oracle.regexp_replace\s*\(\s*([\w\.]+)\s*,\s*('[^']')\s*,\s('[^']*')\s*\)"
    to = "pg_catalog.replace($1, $2, $3)"

    assert body("oracle.regexp_replace(crt_time, '-', '') cnt_dt ", frm, to) == \
        "pg_catalog.replace(crt_time, '-', '') cnt_dt "
    assert body("oracle.regexp_replace(a1.crt_time, '-', '') cnt_dt ", frm, to) == \
        "pg_catalog.replace(a1.crt_time, '-', '') cnt_dt "
    # nested: only the inner (plain-text) call matches
    assert body("oracle.regexp_replace(oracle.regexp_replace(a1.crt_time, '-', ''), ':', '') ", frm, to) == \
        "oracle.regexp_replace(pg_catalog.replace(a1.crt_time, '-', ''), ':', '') "
    # 2+ char 2nd arg -> must NOT match this (plain-text) rule
    assert body("oracle.regexp_replace(crt_time, '-| |:', '') cnt_dt ", frm, to) == \
        "oracle.regexp_replace(crt_time, '-| |:', '') cnt_dt "
    # substr inside -> no match
    assert body("oracle.regexp_replace(substr(crt_time,1,10), '-', '') cnt_dt ", frm, to) == \
        "oracle.regexp_replace(substr(crt_time,1,10), '-', '') cnt_dt "
    # 4th param -> no match
    assert body("oracle.regexp_replace(crt_time, '-', '', 1) cnt_dt ", frm, to) == \
        "oracle.regexp_replace(crt_time, '-', '', 1) cnt_dt "


def test_regexp_replace_regex_rule():
    frm = r"(?i)oracle.regexp_replace\s*\(\s*([\w\.]+)\s*,\s*('[^'][^']+')\s*,\s('[^']*')\s*\)"
    to = "pg_catalog.regexp_replace($1, $2, $3, 'g')"

    assert body("oracle.regexp_replace(crt_time, '-| |:', '') cnt_dt ", frm, to) == \
        "pg_catalog.regexp_replace(crt_time, '-| |:', '', 'g') cnt_dt "
    assert body("oracle.regexp_replace(b.crt_time, '-| |:', '') cnt_dt ", frm, to) == \
        "pg_catalog.regexp_replace(b.crt_time, '-| |:', '', 'g') cnt_dt "
    assert body("oracle.regexp_replace(oracle.regexp_replace(b.crt_time, '-| |:', ''), '-', '') ", frm, to) == \
        "oracle.regexp_replace(pg_catalog.regexp_replace(b.crt_time, '-| |:', '', 'g'), '-', '') "
    # 1-char 2nd arg -> must NOT match this (regex) rule
    assert body("oracle.regexp_replace(crt_time, '-', '') cnt_dt ", frm, to) == \
        "oracle.regexp_replace(crt_time, '-', '') cnt_dt "


def test_matches_whole_string():
    assert jr.matches("abc.py", r"[\s\S]*/+abc.py") is False
    assert jr.matches("x/abc.py", r"[\s\S]*/+abc.py") is True


def test_mid_pattern_global_inline_flag_is_hoisted():
    # Java allows (?i) mid-pattern; Python >=3.11 raises re.error unless it is at
    # position 0. The compat layer must lift it into flags so these rules (e.g. the
    # DSN-name config patterns) work on every supported interpreter, 3.8..3.12.
    assert jr.replace_all("x='VerticaDM'", "'(?i)VerticaDM'", "'HDC'") == "x='HDC'"
    assert jr.replace_all("x='verticadm'", "'(?i)VerticaDM'", "'HDC'") == "x='HDC'"
    # case-sensitive (no flag) must still NOT match a different case
    assert jr.replace_all("x='verticadm'", "'VerticaDM'", "'HDC'") == "x='verticadm'"
    # find / matches honour the hoisted flag too
    assert jr.find("abc VERTICADM def", "(?i)verticadm") is True
    assert jr.matches("VERTICADM", "(?i)verticadm") is True
    # a scoped group (?i:...) and lookahead (?=...) must be left untouched
    assert jr.find("AbC", "(?i:abc)") is True
    assert jr.find("abcd", "abc(?=d)") is True
