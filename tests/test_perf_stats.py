"""Tests for PerfStats / PerfStatsHdfs (M7a).

These classes are pure instrumentation, so the intent worth guarding is the rate
arithmetic and its guards: a rate is -1 before the first interval, -1 when the
interval is 0 seconds (no divide-by-zero), else rows-per-second by integer
division — matching the Java original. print_* must be a silent no-op while the
rate is -1.
"""

from vertica2synxdb.perf.perf_stats import PerfStats, _rate
from vertica2synxdb.perf.perf_stats_hdfs import PerfStatsHdfs


def test_rate_helper():
    assert _rate(100, 10, 8) == 50      # 100 rows over 2 s
    assert _rate(100, 10, 10) == -1     # zero interval
    assert _rate(100, 10, -1) == -1     # no previous sample


def test_rates_minus_one_before_first_interval():
    ps = PerfStats()
    assert ps._read_from_src_rps() == -1
    assert ps._write_to_local_file_rps() == -1
    assert ps._load_from_local_file_rps() == -1
    assert ps._end2end_rps() == -1


def test_read_from_src_rps(monkeypatch):
    ps = PerfStats()
    times = iter([100, 104])
    ps.get_current_time_utc = lambda: next(times)
    ps.set_read_from_src_cur_time()            # pre=-1, cur=100
    ps.set_read_from_src_cur_time()            # pre=100, cur=104
    ps.set_read_from_src_row_total_count(200)
    assert ps._read_from_src_rps() == 50       # 200 // 4


def test_end2end_rps_uses_count_delta(monkeypatch):
    ps = PerfStats()
    times = iter([100, 102])
    ps.get_current_time_utc = lambda: next(times)
    ps.set_end2end_cur_time()                  # pre=-1, cur=100
    ps.set_end2end_row_total_count_cur(0)      # count_pre=-1, count_cur=0
    ps.set_end2end_cur_time()                  # pre=100, cur=102
    ps.set_end2end_row_total_count_cur(200)    # count_pre=0, count_cur=200
    ps.set_end2end_row_total_size_cur(0)
    ps.set_end2end_row_total_size_cur(2000)
    assert ps._end2end_rps() == 100            # (200-0) // (102-100)
    assert ps._end2end_bps() == 1000           # (2000-0) // 2


def test_print_is_noop_before_data():
    # must not raise and must return nothing while rate == -1
    ps = PerfStats()
    assert ps.print_read_from_src_stats() is None
    assert ps.print_stats(1000, 0) is None


def test_hdfs_rps_and_noop(monkeypatch):
    ph = PerfStatsHdfs()
    assert ph._export_to_hdfs_file_rps() == -1
    assert ph.print_stats(10, 0) is None
    times = iter([100, 105])
    ph.get_current_time_utc = lambda: next(times)
    ph.set_load_from_hdfs_file_cur_time()
    ph.set_load_from_hdfs_file_cur_time()
    ph.set_load_from_hdfs_file_row_total_count(500)
    assert ph._load_from_hdfs_file_rps() == 100  # 500 // 5
