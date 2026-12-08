"""Ported from StringUtilityTest.java (test1)."""

from vertica2synxdb.utility import string_utility as su

_PREFIX = "tb_dws_ct_vona_commu_day2_dup_dist_col"


def test_schema_table_name():
    assert su.get_schema_name("aa.bb") == "aa"
    assert su.get_table_name("aa.bb") == "bb"

    assert su.get_schema_name("bb") == ""
    assert su.get_table_name("bb") == "bb"

    assert su.compose_table_name("aa", "bb") == "aa.bb"
    assert su.compose_table_name("", "bb") == "bb"
    assert su.compose_table_name(None, "bb") == "bb"


def test_remove_dup_items_middle():
    src = (
        "{p}.statis_date, {p}.hour_id, {p}.prov_code, {p}.area_code, "
        "{p}.hour_id, {p}.prov_code"
    ).format(p=_PREFIX)
    expect = "{p}.statis_date, {p}.hour_id, {p}.prov_code, {p}.area_code".format(p=_PREFIX)
    assert su.remove_dup_items_in_str(src) == expect


def test_remove_dup_items_end():
    src = (
        "{p}.statis_date, {p}.hour_id, {p}.prov_code, {p}.area_code, "
        "{p}.hour_id, {p}.prov_code, {p}.area_code"
    ).format(p=_PREFIX)
    expect = "{p}.statis_date, {p}.hour_id, {p}.prov_code, {p}.area_code".format(p=_PREFIX)
    assert su.remove_dup_items_in_str(src) == expect


def test_remove_dup_items_head():
    src = (
        "{p}.statis_date, {p}.hour_id, {p}.prov_code, {p}.area_code, "
        "{p}.statis_date,{p}.hour_id, {p}.prov_code"
    ).format(p=_PREFIX)
    expect = "{p}.statis_date, {p}.hour_id, {p}.prov_code, {p}.area_code".format(p=_PREFIX)
    assert su.remove_dup_items_in_str(src) == expect


def test_remove_dup_items_no_schema():
    src = "statis_date, hour_id, prov_code, area_code, hour_id, prov_code"
    expect = "statis_date, hour_id, prov_code, area_code"
    assert su.remove_dup_items_in_str(src) == expect
