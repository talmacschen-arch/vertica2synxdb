"""File helpers, ported from com.hashdata.vt2hd.utility.FileUtility.

``list_files`` recurses (returns leaf files only), matching the Java version.
``generate_hdfs_data_delete_cmd`` is ported to take explicit HDFS parameters
instead of a JobContext (the JobContext getters land in M3); behaviour is
unchanged.
"""

import os
import re
import stat
from typing import Dict, List, Optional

from . import log_utility
from . import process_utility

__all__ = [
    "read_column_data_type_file",
    "read_file_and_flatten",
    "create_dir_no_log",
    "create_dir",
    "remove_dir",
    "remove_file",
    "list_files",
    "count_dir_file_total_lines",
    "get_file_name",
    "set_file_permission",
    "get_path_normalized",
    "get_hdfs_path_normalized",
    "no_leading_slash",
    "generate_hdfs_data_delete_cmd",
]


def read_column_data_type_file(file_name: str) -> Dict[str, str]:
    """Parse ``name | type`` lines into a dict. Raises on malformed lines."""
    col_types: Dict[str, str] = {}
    file_content = read_file_and_flatten(file_name)
    for i, line in enumerate(file_content):
        items = line.split("|")
        if len(items) != 2:
            raise ValueError(
                "Invalid line, file [%s], line# [%d], line content [%s], items.length [%d] "
                % (file_name, i + 1, line, len(items))
            )
        col_types[items[0].strip()] = items[1].strip()
    return col_types


def read_file_and_flatten(file_name: str) -> Optional[List[str]]:
    """Read non-empty, stripped lines. Returns None for an empty file (as Java)."""
    with open(file_name, "r", encoding="utf-8") as f:
        content = f.read().splitlines()
    if len(content) < 1:
        return None
    return [line.strip() for line in content if line.strip() != ""]


def create_dir_no_log(dir_name: Optional[str]) -> bool:
    """Create a directory tree if missing. Returns True only if it was created."""
    if dir_name:
        if not os.path.exists(dir_name):
            try:
                os.makedirs(dir_name)
                return True
            except OSError:
                return False
    return False


def create_dir(dir_name: Optional[str]) -> None:
    """Create a directory and verify it exists (defends against silent mkdir fail)."""
    did_create = create_dir_no_log(dir_name)
    if did_create:
        log_utility.print_run_info_f("create directory [%s]\n", dir_name)
    if not dir_name or not os.path.isdir(dir_name):
        raise ValueError("fail to create directory [%s] " % dir_name)


def remove_dir(dir_name: Optional[str]) -> None:
    if dir_name and os.path.exists(dir_name) and os.path.isdir(dir_name):
        log_utility.print_run_info_f("remove directory [%s]\n", dir_name)
        _delete_directory(dir_name)


def _delete_directory(directory: str) -> None:
    try:
        entries = os.listdir(directory)
    except OSError:
        entries = []
    for name in entries:
        path = os.path.join(directory, name)
        if os.path.isdir(path) and not os.path.islink(path):
            _delete_directory(path)
        else:
            try:
                os.remove(path)
            except OSError:
                pass
    try:
        os.rmdir(directory)
    except OSError:
        pass


def remove_file(file_name: Optional[str]) -> None:
    if file_name and os.path.exists(file_name) and os.path.isfile(file_name):
        log_utility.print_run_info_f("remove file [%s]\n", file_name)
        try:
            os.remove(file_name)
        except OSError:
            pass


def list_files(directory: str) -> List[str]:
    """Recursively list leaf file paths under ``directory`` (dirs excluded)."""
    result: List[str] = []
    try:
        entries = os.listdir(directory)
    except OSError:
        return result
    for name in entries:
        path = os.path.join(directory, name)
        if os.path.isdir(path):
            result.extend(list_files(path))
        else:
            result.append(path)
    return result


def count_dir_file_total_lines(path_name: str) -> int:
    """Total line count across all regular files directly under ``path_name``."""
    total = 0
    for name in os.listdir(path_name):
        path = os.path.join(path_name, name)
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                total += sum(1 for _ in f)
    return total


def get_file_name(path_name: str) -> str:
    """The basename after the last ``/`` (input is stripped first, as Java)."""
    p = path_name.strip()
    return p[p.rfind("/") + 1:]


def set_file_permission(dir_file: str) -> None:
    """chmod 0777 (rwxrwxrwx), matching the Java PosixFilePermission set."""
    os.chmod(
        dir_file,
        stat.S_IRWXU | stat.S_IRWXG | stat.S_IRWXO,
    )


def get_path_normalized(path: str) -> str:
    """Collapse ``/./`` to ``/`` (repeatedly) then ``//`` to ``/``."""
    x1 = path
    x2 = re.sub(r"/\./", "/", x1)
    while x2 != x1:
        x1 = x2
        x2 = re.sub(r"/\./", "/", x1)
    return x2.replace("//", "/")


def get_hdfs_path_normalized(path: str) -> str:
    return get_path_normalized(path)


def no_leading_slash(path: str) -> str:
    return re.sub(r"^/+", "", path, count=1)


def generate_hdfs_data_delete_cmd(hdfs_host: str, hdfs_port: str, hdfs_dir: str,
                                  hdfs_tabledata_clean_user: str, action: str) -> None:
    """Build (and optionally run) a WebHDFS recursive DELETE curl command."""
    url = ("http://%s:%s/webhdfs/v1/%s?op=DELETE&user.name=%s&recursive=true"
           % (hdfs_host, hdfs_port, hdfs_dir, hdfs_tabledata_clean_user))
    log_utility.print_run_info_f("curl -i -X DELETE %s", url)

    if action.lower() == "execute":
        try:
            out = process_utility.exec_cmd_way2(["curl", "-i", "-X", "DELETE", url])
            log_utility.print_run_info_f("Execution result \n %s \n", out)
        except Exception:
            log_utility.print_run_info_f("Failed to delete hdfs file, [%s] \n", hdfs_dir)
