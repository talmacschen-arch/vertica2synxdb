"""Ported from DataUtilityTest.java (test_DataUtility_compareValue)."""

from vertica2synxdb.utility.data_utility import compare_value, calculate_percentage_str


def test_compare_value():
    assert compare_value("324", "324", 9) is True
    assert compare_value("324", "325", 9) is False

    assert compare_value("324.600", "324.600", 9) is True
    assert compare_value("324.600", "325.070", 9) is False

    assert compare_value("324.600", "324.6000000", 9) is True

    assert compare_value("54.0", "54.0003000000000000", 9) is False
    assert compare_value("54.0", "54.0003000000000000", 3) is True
    assert compare_value("54.0", "54.0003000000000000", 4) is False

    assert compare_value("324,54.0", "324,54.0003000000000000", 9) is False
    assert compare_value("324,54.0", "324,54.0000000000000000", 9) is True


def test_calculate_percentage_str():
    # not asserted in the Java test, but documents the expected format
    assert calculate_percentage_str(100, 100) == "100%"
    assert calculate_percentage_str(1, 2) == " 50%"
    assert calculate_percentage_str(0, 100) == "  0%"
