"""Throughput statistics for the HDFS data path, ported from perf/PerfStatsHdfs.java.

Same contract as PerfStats but three phases (export-to-hdfs, load-from-hdfs,
end-to-end) and rows only (no byte totals). Pure instrumentation; seconds unit
(see perf_stats.py). Note the Java field/JSON key under export-to-hdfs is literally
``writeToLocalFileRowTotalCount`` (a copy-paste in the original) — kept verbatim so
log output matches byte-for-byte.
"""

import time

from ..utility import log_utility


def _rate(total, cur_time, pre_time):
    if pre_time == -1:
        return -1
    if (cur_time - pre_time) == 0:
        return -1
    return total // (cur_time - pre_time)


class PerfStatsHdfs:
    def __init__(self) -> None:
        self.export_to_hdfs_file_pre_time = -1
        self.export_to_hdfs_file_cur_time = -1
        self.export_to_hdfs_file_row_total_count = -1

        self.load_from_hdfs_file_pre_time = -1
        self.load_from_hdfs_file_cur_time = -1
        self.load_from_hdfs_file_row_total_count = -1

        self.end2end_pre_time = -1
        self.end2end_cur_time = -1
        self.end2end_row_total_count_pre = -1
        self.end2end_row_total_count_cur = -1

    @staticmethod
    def get_current_time_utc() -> int:
        return int(time.time())

    # ---- export to hdfs ----------------------------------------------------
    def set_export_to_hdfs_file_cur_time(self) -> None:
        self.export_to_hdfs_file_pre_time = self.export_to_hdfs_file_cur_time
        self.export_to_hdfs_file_cur_time = self.get_current_time_utc()

    def set_export_to_hdfs_file_row_total_count(self, v: int) -> None:
        self.export_to_hdfs_file_row_total_count = v

    def _export_to_hdfs_file_rps(self) -> int:
        return _rate(self.export_to_hdfs_file_row_total_count,
                     self.export_to_hdfs_file_cur_time, self.export_to_hdfs_file_pre_time)

    def get_export_to_hdfs_file_stats(self) -> str:
        return ('"export-to-hdfs-file": { "export-to-hdfs-file-rps": %d, '
                '"detail": { "writeToLocalFileRowTotalCount": %d, '
                '"writeToLocalFileCurTime": %d, "writeToLocalFilePreTime": %d } } ' % (
                    self._export_to_hdfs_file_rps(), self.export_to_hdfs_file_row_total_count,
                    self.export_to_hdfs_file_cur_time, self.export_to_hdfs_file_pre_time))

    # ---- load from hdfs ----------------------------------------------------
    def set_load_from_hdfs_file_cur_time(self) -> None:
        self.load_from_hdfs_file_pre_time = self.load_from_hdfs_file_cur_time
        self.load_from_hdfs_file_cur_time = self.get_current_time_utc()

    def set_load_from_hdfs_file_row_total_count(self, v: int) -> None:
        self.load_from_hdfs_file_row_total_count = v

    def _load_from_hdfs_file_rps(self) -> int:
        return _rate(self.load_from_hdfs_file_row_total_count,
                     self.load_from_hdfs_file_cur_time, self.load_from_hdfs_file_pre_time)

    def get_load_from_hdfs_file_stats(self) -> str:
        return ('"load-from-hdfs-file": { "load-from-hdfs-file-rps": %d, '
                '"detail": { "loadFromHdfsFileRowTotalCount": %d, '
                '"loadFromHdfsFileCurTime": %d, "loadFromHdfsFilePreTime": %d } } ' % (
                    self._load_from_hdfs_file_rps(), self.load_from_hdfs_file_row_total_count,
                    self.load_from_hdfs_file_cur_time, self.load_from_hdfs_file_pre_time))

    # ---- end to end --------------------------------------------------------
    def set_end2end_cur_time(self) -> None:
        self.end2end_pre_time = self.end2end_cur_time
        self.end2end_cur_time = self.get_current_time_utc()

    def set_end2end_row_total_count_cur(self, row_total_count: int) -> None:
        self.end2end_row_total_count_pre = self.end2end_row_total_count_cur
        self.end2end_row_total_count_cur = row_total_count

    def _end2end_rps(self) -> int:
        if self.end2end_row_total_count_pre == -1:
            return -1
        if (self.end2end_cur_time - self.end2end_pre_time) == 0:
            return -1
        return ((self.end2end_row_total_count_cur - self.end2end_row_total_count_pre)
                // (self.end2end_cur_time - self.end2end_pre_time))

    def get_end2end_stats(self) -> str:
        return ('"end-to-end": { "end-to-end-rps": %d, '
                '"detail": { "end2EndRowTotalCountCur": %d, "end2EndRowTotalCountPre": %d, '
                '"end2EndCurTime": %d, "end2EndPreTime": %d } } ' % (
                    self._end2end_rps(), self.end2end_row_total_count_cur,
                    self.end2end_row_total_count_pre, self.end2end_cur_time, self.end2end_pre_time))

    def print_stats(self, total_rows_need_to_do: int, total_rows_already_do: int) -> None:
        if self.end2end_row_total_count_pre == -1:
            return
        log_utility.print_run_info_f("-- Performance Statistic Data (HDFS way) Begin --\n")
        remaining_time_str = '"remaining-time": "N/A" '
        rps = self._end2end_rps()
        if rps > 0:
            remaining_time_str = ('"remaining-time": "seconds: %d (minute: %d)" ' % (
                (total_rows_need_to_do - total_rows_already_do) // rps,
                (total_rows_need_to_do - total_rows_already_do) // rps // 60))
        log_utility.print_run_info_f(
            "\n{ \n\t%s, \n\t%s, \n\t%s, \n\t%s \n} \n",
            self.get_export_to_hdfs_file_stats(), self.get_load_from_hdfs_file_stats(),
            self.get_end2end_stats(), remaining_time_str)
        log_utility.print_run_info_f("-- Performance Statistic Data (HDFS way) End --\n")
