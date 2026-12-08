"""Ported from MessageUtility semantics."""

from vertica2synxdb.utility import message_utility as mu


def test_run_result_str_code():
    assert mu.get_run_result_str_code(True) == "PASS"
    assert mu.get_run_result_str_code(False) == "FAIL"


def test_run_result_str_code_sysdb():
    assert mu.get_run_result_str_code_sysdb(True) == "pass"
    assert mu.get_run_result_str_code_sysdb(False) == "fail"
