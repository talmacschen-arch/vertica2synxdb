"""Ported from FileUtility semantics."""

import os
import stat

from vertica2synxdb.utility import file_utility as fu


def test_create_dir_no_log_and_create_dir(tmp_path):
    d = tmp_path / "a" / "b" / "c"
    assert fu.create_dir_no_log(str(d)) is True
    assert d.is_dir()
    # second time: already exists -> False
    assert fu.create_dir_no_log(str(d)) is False
    # empty/None -> False, no raise
    assert fu.create_dir_no_log("") is False
    assert fu.create_dir_no_log(None) is False
    # create_dir verifies existence (no raise)
    fu.create_dir(str(tmp_path / "x"))
    assert (tmp_path / "x").is_dir()


def test_remove_file_and_dir(tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("hi", encoding="utf-8")
    fu.remove_file(str(f))
    assert not f.exists()
    # non-existent file / None -> no raise
    fu.remove_file(str(tmp_path / "nope"))
    fu.remove_file(None)

    sub = tmp_path / "sub"
    (sub / "deep").mkdir(parents=True)
    (sub / "deep" / "g.txt").write_text("x", encoding="utf-8")
    fu.remove_dir(str(sub))
    assert not sub.exists()


def test_list_files_recursive(tmp_path):
    (tmp_path / "d1" / "d2").mkdir(parents=True)
    (tmp_path / "top.txt").write_text("", encoding="utf-8")
    (tmp_path / "d1" / "a.txt").write_text("", encoding="utf-8")
    (tmp_path / "d1" / "d2" / "b.txt").write_text("", encoding="utf-8")
    files = sorted(os.path.basename(p) for p in fu.list_files(str(tmp_path)))
    assert files == ["a.txt", "b.txt", "top.txt"]


def test_count_dir_file_total_lines(tmp_path):
    (tmp_path / "f1.txt").write_text("a\nb\nc\n", encoding="utf-8")
    (tmp_path / "f2.txt").write_text("x\ny\n", encoding="utf-8")
    (tmp_path / "subdir").mkdir()  # directories are skipped
    assert fu.count_dir_file_total_lines(str(tmp_path)) == 5


def test_get_file_name():
    assert fu.get_file_name("/a/b/c.sql") == "c.sql"
    assert fu.get_file_name("  /a/b/c.sql  ") == "c.sql"
    assert fu.get_file_name("bare.txt") == "bare.txt"


def test_get_path_normalized():
    assert fu.get_path_normalized("/a/./b/./c") == "/a/b/c"
    assert fu.get_path_normalized("/a//b") == "/a/b"
    assert fu.get_path_normalized("/tmp/./x//y/./z") == "/tmp/x/y/z"
    assert fu.get_hdfs_path_normalized("/a/./b") == "/a/b"


def test_no_leading_slash():
    assert fu.no_leading_slash("///a/b") == "a/b"
    assert fu.no_leading_slash("/a") == "a"
    assert fu.no_leading_slash("a/b") == "a/b"


def test_read_file_and_flatten(tmp_path):
    p = tmp_path / "f.txt"
    p.write_text("  a  \n\n  b\n   \nc\n", encoding="utf-8")
    assert fu.read_file_and_flatten(str(p)) == ["a", "b", "c"]

    empty = tmp_path / "empty.txt"
    empty.write_text("", encoding="utf-8")
    assert fu.read_file_and_flatten(str(empty)) is None


def test_read_column_data_type_file(tmp_path):
    p = tmp_path / "cols.txt"
    p.write_text(
        " statis_month               | varchar\n"
        " aggtransspace              | int4\n",
        encoding="utf-8",
    )
    result = fu.read_column_data_type_file(str(p))
    assert result == {"statis_month": "varchar", "aggtransspace": "int4"}


def test_set_file_permission(tmp_path):
    f = tmp_path / "f.sh"
    f.write_text("echo", encoding="utf-8")
    fu.set_file_permission(str(f))
    mode = stat.S_IMODE(os.stat(str(f)).st_mode)
    assert mode == 0o777
