"""Ported from ProcessUtility semantics (stdout-only capture)."""

from vertica2synxdb.utility import process_utility as pu


def test_exec_cmd_single_string():
    assert pu.exec_cmd("echo hello") == "hello\n"


def test_exec_cmd_way2_arg_list():
    assert pu.exec_cmd_way2(["echo", "a", "b"]) == "a b\n"


def test_multiline_output():
    # printf emits two lines; each line is re-terminated with "\n"
    out = pu.exec_cmd_way2(["printf", "l1\nl2\n"])
    assert out == "l1\nl2\n"


def test_stdout_only_no_stderr():
    # stderr is discarded; only stdout is returned
    out = pu.exec_cmd_way2(["sh", "-c", "echo out; echo err 1>&2"])
    assert out == "out\n"
