"""Throughput statistics for the local-file data path, ported from perf/PerfStats.java.

Pure instrumentation: it times four phases (read-from-source, write-to-local-file,
load-from-local-file, end-to-end), tracks row/byte totals, and logs rows-per-second
and bytes-per-second. It never influences what data is migrated.

Time unit: Java used ``System.currentTimeMillis()`` and, because the value is 13
digits, set ``returnValueIsMilli=false`` so ``getCurrentTimeUTC()`` returned
*seconds* (``/1000``). This port uses ``int(time.time())`` (seconds) directly — the
same unit — so RPS/BPS are rows/bytes per second, as in Java. Rate getters return
-1 before the first interval, and -1 when the interval is 0 seconds (matching Java's
guard that avoids divide-by-zero); ``print_*`` is a no-op while the rate is -1.
"""

import time

from ..utility import log_utility


def _rate(total, cur_time, pre_time):
    """rows|bytes per second over [pre_time, cur_time]; -1 if not computable.

    Mirrors Java: -1 when no previous sample, -1 when the interval is 0, else
    integer division (both operands non-negative here, so // matches Java's
    toward-zero long division).
    """
    if pre_time == -1:
        return -1
    if (cur_time - pre_time) == 0:
        return -1
    return total // (cur_time - pre_time)


class PerfStats:
    def __init__(self) -> None:
        self.read_from_src_pre_time = -1
        self.read_from_src_cur_time = -1
        self.read_from_src_row_total_count = -1
        self.read_from_src_row_total_size = -1

        self.write_to_local_file_pre_time = -1
        self.write_to_local_file_cur_time = -1
        self.write_to_local_file_row_total_count = -1
        self.write_to_local_file_row_total_size = -1

        self.load_from_local_file_pre_time = -1
        self.load_from_local_file_cur_time = -1
        self.load_from_local_file_row_total_count = -1
        self.load_from_local_file_row_total_size = -1

        self.end2end_pre_time = -1
        self.end2end_cur_time = -1
        self.end2end_row_total_count_pre = -1
        self.end2end_row_total_count_cur = -1
        self.end2end_row_total_size_pre = -1
        self.end2end_row_total_size_cur = -1

    @staticmethod
    def get_current_time_utc() -> int:
        return int(time.time())

    # ---- read from source --------------------------------------------------
    def set_read_from_src_cur_time(self) -> None:
        self.read_from_src_pre_time = self.read_from_src_cur_time
        self.read_from_src_cur_time = self.get_current_time_utc()

    def set_read_from_src_row_total_count(self, v: int) -> None:
        self.read_from_src_row_total_count = v

    def set_read_from_src_row_total_size(self, v: int) -> None:
        self.read_from_src_row_total_size = v

    def get_read_from_src_row_total_count(self) -> int:
        return self.read_from_src_row_total_count

    def get_read_from_src_row_total_size(self) -> int:
        return self.read_from_src_row_total_size

    def _read_from_src_rps(self) -> int:
        return _rate(self.read_from_src_row_total_count,
                     self.read_from_src_cur_time, self.read_from_src_pre_time)

    def _read_from_src_bps(self) -> int:
        return _rate(self.read_from_src_row_total_size,
                     self.read_from_src_cur_time, self.read_from_src_pre_time)

    def get_read_from_src_stats(self) -> str:
        return ('"read-from-source": { "read-from-source-rps": %d, "read-from-source-bps": %d, '
                '"detail": { "readFromSrcRowTotalCount": %d, "readFromSrcRowTotalSize": %d, '
                '"readFromSrcCurTime": %d, "readFromSrcPreTime": %d } } ' % (
                    self._read_from_src_rps(), self._read_from_src_bps(),
                    self.read_from_src_row_total_count, self.read_from_src_row_total_size,
                    self.read_from_src_cur_time, self.read_from_src_pre_time))

    def print_read_from_src_stats(self) -> None:
        if self._read_from_src_rps() == -1:
            return
        log_utility.print_run_info_f("-- Performance Statistic Data (ReadFromSrc) Begin --\n")
        log_utility.print_run_info_f("\n{ \n\t%s \n} \n", self.get_read_from_src_stats())
        log_utility.print_run_info_f("-- Performance Statistic Data (ReadFromSrc) End --\n")

    # ---- write to local file ----------------------------------------------
    def set_write_to_local_file_cur_time(self) -> None:
        self.write_to_local_file_pre_time = self.write_to_local_file_cur_time
        self.write_to_local_file_cur_time = self.get_current_time_utc()

    def set_write_to_local_file_row_total_count(self, v: int) -> None:
        self.write_to_local_file_row_total_count = v

    def set_write_to_local_file_row_total_size(self, v: int) -> None:
        self.write_to_local_file_row_total_size = v

    def _write_to_local_file_rps(self) -> int:
        return _rate(self.write_to_local_file_row_total_count,
                     self.write_to_local_file_cur_time, self.write_to_local_file_pre_time)

    def _write_to_local_file_bps(self) -> int:
        return _rate(self.write_to_local_file_row_total_size,
                     self.write_to_local_file_cur_time, self.write_to_local_file_pre_time)

    def get_write_to_local_file_stats(self) -> str:
        return ('"write-to-local-file": { "write-to-local-file-rps": %d, "write-to-local-file-bps": %d, '
                '"detail": { "writeToLocalFileRowTotalCount": %d, "writeToLocalFileRowTotalSize": %d, '
                '"writeToLocalFileCurTime": %d, "writeToLocalFilePreTime": %d } } ' % (
                    self._write_to_local_file_rps(), self._write_to_local_file_bps(),
                    self.write_to_local_file_row_total_count, self.write_to_local_file_row_total_size,
                    self.write_to_local_file_cur_time, self.write_to_local_file_pre_time))

    def print_write_to_local_file_stats(self) -> None:
        if self._write_to_local_file_rps() == -1:
            return
        log_utility.print_run_info_f("-- Performance Statistic Data (WriteToLocalFile) Begin --\n")
        log_utility.print_run_info_f("\n{ \n\t%s \n} \n", self.get_write_to_local_file_stats())
        log_utility.print_run_info_f("-- Performance Statistic Data (WriteToLocalFile) End --\n")

    # ---- load from local file ---------------------------------------------
    def set_load_from_local_file_cur_time(self) -> None:
        self.load_from_local_file_pre_time = self.load_from_local_file_cur_time
        self.load_from_local_file_cur_time = self.get_current_time_utc()

    def set_load_from_local_file_row_total_count(self, v: int) -> None:
        self.load_from_local_file_row_total_count = v

    def set_load_from_local_file_row_total_size(self, v: int) -> None:
        self.load_from_local_file_row_total_size = v

    def _load_from_local_file_rps(self) -> int:
        return _rate(self.load_from_local_file_row_total_count,
                     self.load_from_local_file_cur_time, self.load_from_local_file_pre_time)

    def _load_from_local_file_bps(self) -> int:
        return _rate(self.load_from_local_file_row_total_size,
                     self.load_from_local_file_cur_time, self.load_from_local_file_pre_time)

    def get_load_from_local_file_stats(self) -> str:
        return ('"load-from-local-file": { "load-from-local-file-rps": %d, "load-from-local-file-bps": %d, '
                '"detail": { "loadFromLocalFileRowTotalCount": %d, "loadFromLocalFileRowTotalSize": %d, '
                '"loadFromLocalFileCurTime": %d, "loadFromLocalFilePreTime": %d } } ' % (
                    self._load_from_local_file_rps(), self._load_from_local_file_bps(),
                    self.load_from_local_file_row_total_count, self.load_from_local_file_row_total_size,
                    self.load_from_local_file_cur_time, self.load_from_local_file_pre_time))

    def print_load_from_local_file_stats(self) -> None:
        if self._load_from_local_file_rps() == -1:
            return
        log_utility.print_run_info_f("-- Performance Statistic Data (LoadFromLocalFile) Begin --\n")
        log_utility.print_run_info_f("\n{ \n\t%s \n} \n", self.get_load_from_local_file_stats())
        log_utility.print_run_info_f("-- Performance Statistic Data (LoadFromLocalFile) End --\n")

    # ---- end to end --------------------------------------------------------
    def set_end2end_cur_time(self) -> None:
        self.end2end_pre_time = self.end2end_cur_time
        self.end2end_cur_time = self.get_current_time_utc()

    def set_end2end_row_total_count_cur(self, row_total_count: int) -> None:
        self.end2end_row_total_count_pre = self.end2end_row_total_count_cur
        self.end2end_row_total_count_cur = row_total_count

    def set_end2end_row_total_size_cur(self, row_total_size: int) -> None:
        self.end2end_row_total_size_pre = self.end2end_row_total_size_cur
        self.end2end_row_total_size_cur = row_total_size

    def _end2end_rps(self) -> int:
        if self.end2end_row_total_count_pre == -1:
            return -1
        if (self.end2end_cur_time - self.end2end_pre_time) == 0:
            return -1
        return ((self.end2end_row_total_count_cur - self.end2end_row_total_count_pre)
                // (self.end2end_cur_time - self.end2end_pre_time))

    def _end2end_bps(self) -> int:
        if self.end2end_row_total_size_pre == -1:
            return -1
        if (self.end2end_cur_time - self.end2end_pre_time) == 0:
            return -1
        return ((self.end2end_row_total_size_cur - self.end2end_row_total_size_pre)
                // (self.end2end_cur_time - self.end2end_pre_time))

    def get_end2end_stats(self) -> str:
        return ('"end-to-end": { "end-to-end-rps": %d, "end-to-end-bps": %d, '
                '"detail": { "end2EndRowTotalCountCur": %d, "end2EndRowTotalCountPre": %d, '
                '"end2EndRowTotalSizeCur": %d, "end2EndRowTotalSizePre": %d, '
                '"end2EndCurTime": %d, "end2EndPreTime": %d } } ' % (
                    self._end2end_rps(), self._end2end_bps(),
                    self.end2end_row_total_count_cur, self.end2end_row_total_count_pre,
                    self.end2end_row_total_size_cur, self.end2end_row_total_size_pre,
                    self.end2end_cur_time, self.end2end_pre_time))

    def print_stats(self, total_rows_need_to_do: int, total_rows_already_do: int) -> None:
        if self.end2end_row_total_size_pre == -1:
            return
        log_utility.print_run_info_f("-- Performance Statistic Data Begin --\n")
        remaining_time_str = '"remaining-time": "N/A" '
        rps = self._end2end_rps()
        if rps > 0:
            remaining_time_str = ('"remaining-time": "seconds: %d (minute: %d)" ' % (
                (total_rows_need_to_do - total_rows_already_do) // rps,
                (total_rows_need_to_do - total_rows_already_do) // rps // 60))
        log_utility.print_run_info_f(
            "\n{ \n\t%s, \n\t%s, \n\t%s, \n\t%s, \n\t%s \n} \n",
            self.get_read_from_src_stats(), self.get_write_to_local_file_stats(),
            self.get_load_from_local_file_stats(), self.get_end2end_stats(), remaining_time_str)
        log_utility.print_run_info_f("-- Performance Statistic Data End --\n")
