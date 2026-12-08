"""Ported from FileWriterUtil semantics."""

from vertica2synxdb.utility.file_writer_util import write_to_file


def test_write_with_newline(tmp_path):
    p = tmp_path / "out.txt"
    write_to_file(str(p), ["a", "b", "c"], True)
    assert p.read_text(encoding="utf-8") == "a\nb\nc\n"


def test_write_without_newline(tmp_path):
    p = tmp_path / "out.txt"
    write_to_file(str(p), ["a", "b", "c"], False)
    assert p.read_text(encoding="utf-8") == "abc"


def test_write_truncates(tmp_path):
    p = tmp_path / "out.txt"
    p.write_text("old content", encoding="utf-8")
    write_to_file(str(p), ["new"], True)
    assert p.read_text(encoding="utf-8") == "new\n"
