"""Ported from DateUtilityTest.java (test_flattenInputDateString)."""

from vertica2synxdb.utility.date_utility import flatten_input_date_string as flat


def test_single_day():
    assert flat("20231017") == ["20231017"]


def test_same_month():
    assert flat("20231017-20231021") == [
        "20231017", "20231018", "20231019", "20231020", "20231021",
    ]


def test_cross_month_31_days():
    assert flat("20231028-20231102") == [
        "20231028", "20231029", "20231030", "20231031", "20231101", "20231102",
    ]


def test_cross_month_30_days():
    assert flat("20230928-20231002") == [
        "20230928", "20230929", "20230930", "20231001", "20231002",
    ]


def test_cross_month_28_days():
    assert flat("20230226-20230302") == [
        "20230226", "20230227", "20230228", "20230301", "20230302",
    ]


def test_cross_year_day():
    assert flat("20221226-20230102") == [
        "20221226", "20221227", "20221228", "20221229",
        "20221230", "20221231", "20230101", "20230102",
    ]


def test_month_same_year():
    assert flat("202209-202211") == ["202209", "202210", "202211"]


def test_month_cross_year():
    assert flat("202211-202302") == ["202211", "202212", "202301", "202302"]


def test_year_same_century():
    assert flat("2020-2022") == ["2020", "2021", "2022"]


def test_combined_multiple_style():
    src = "20231017,20231019-20231021,20231029-20231102,20221228-20230102"
    assert flat(src) == [
        "20231017",
        "20231019", "20231020", "20231021",
        "20231029", "20231030", "20231031", "20231101", "20231102",
        "20221228", "20221229", "20221230", "20221231",
        "20230101", "20230102",
    ]


def test_none_returns_empty():
    assert flat(None) == []
