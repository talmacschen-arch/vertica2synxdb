"""Result-code strings, ported from com.hashdata.vt2hd.utility.MessageUtility."""

__all__ = ["get_run_result_str_code", "get_run_result_str_code_sysdb"]


def get_run_result_str_code(result: bool) -> str:
    """``"PASS"`` / ``"FAIL"``."""
    return "PASS" if result else "FAIL"


def get_run_result_str_code_sysdb(result: bool) -> str:
    """Lowercased result code for the system db (``"pass"`` / ``"fail"``)."""
    return get_run_result_str_code(result).lower()
