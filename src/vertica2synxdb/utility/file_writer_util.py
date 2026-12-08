"""File writing, ported from com.hashdata.vt2hd.utility.FileWriterUtil."""

from typing import List

__all__ = ["write_to_file"]


def write_to_file(file_path: str, lines: List[str], new_line: bool) -> None:
    """Write ``lines`` to ``file_path`` (truncating), one per line if ``new_line``.

    Mirrors Java BufferedWriter.newLine(), i.e. ``\\n`` is appended after each
    line when ``new_line`` is True. IO errors are swallowed, as in the original.
    """
    try:
        with open(file_path, "w", encoding="utf-8") as writer:
            for line in lines:
                writer.write(line)
                if new_line:
                    writer.write("\n")
    except IOError:
        import traceback
        traceback.print_exc()
