"""Ported from CheckUtility semantics."""

import pytest

from vertica2synxdb.utility import check_utility as cu


def test_is_numeric():
    assert cu.is_numeric("12345") is True
    assert cu.is_numeric("0") is True
    assert cu.is_numeric("") is False
    assert cu.is_numeric(None) is False
    assert cu.is_numeric("12a") is False
    assert cu.is_numeric("-1") is False
    assert cu.is_numeric("1.5") is False
    assert cu.is_numeric(" 1") is False


def test_check_null_empty():
    cu.check_null_empty("port", "5432", "ctx")  # ok, no raise
    with pytest.raises(ValueError):
        cu.check_null_empty("port", "", "ctx")
    with pytest.raises(ValueError):
        cu.check_null_empty("port", None, "ctx")


def test_check_numeric():
    cu.check_numeric("port", "5432", "ctx")  # ok
    with pytest.raises(ValueError):
        cu.check_numeric("port", "abc", "ctx")
    with pytest.raises(ValueError):
        cu.check_numeric("port", "", "ctx")
