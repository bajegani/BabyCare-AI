"""Synthetic measurement contracts for the Linux transport harness."""
from io import StringIO
import os
import unittest
from unittest.mock import patch

from tools.validation import transport_soak as soak


class TransportResources(unittest.TestCase):
    def test_nearest_rank_milliseconds(self):
        samples = soak.Samples()
        for value in reversed(range(1, 102)):
            samples.append(value / 1000)
        self.assertEqual(samples.percentiles(), (51, 96, 100, 101))

    def test_proc_units_and_field_selection(self):
        text = "VmHWM:\t 900 kB\nThreads:\t4\nOther: text\n"
        with patch("builtins.open", return_value=StringIO(text)):
            self.assertEqual(soak.proc_fields("fixture", {"VmHWM", "Threads"}),
                             {"VmHWM": 900, "Threads": 4})

    def test_closed_fd_ignored_and_socket_counted(self):
        with patch.object(os, "listdir", return_value=["1", "2", "3"]), \
                patch.object(os, "fstat", side_effect=[
                    os.stat_result((soak.stat.S_IFSOCK,) + (0,) * 9),
                    OSError(soak.errno.EBADF, "closed"),
                    os.stat_result((soak.stat.S_IFREG,) + (0,) * 9)]):
            self.assertEqual(soak.descriptor_counts(), (2, 1))

    def test_unavailable_trace_is_unknown_and_peaks_are_separate(self):
        with patch.object(soak.tracemalloc, "is_tracing", return_value=False), \
                patch.object(soak, "proc_fields", side_effect=[
                    dict(VmRSS=110, VmHWM=130, Threads=2),
                    dict(Rss=111, Anonymous=22, Private_Dirty=20)]), \
                patch.object(soak, "descriptor_counts", return_value=(7, 4)), \
                patch.object(soak, "getrusage") as usage:
            usage.return_value.ru_maxrss = 65536
            row = soak.resources()
        self.assertEqual((row["rss_kib"], row["image_hwm_kib"], row["self_max_kib"]),
                         (111, 130, 65536))
        self.assertIsNone(row["traced_bytes"])
        self.assertIsNone(row["trace_peak_bytes"])
        self.assertIsNone(row["tracer_bytes"])
