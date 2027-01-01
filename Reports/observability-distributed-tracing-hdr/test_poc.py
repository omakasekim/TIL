"""Unit tests for Year 4 Module 17: Distributed Tracing & HDR Histogram."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_17_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestTracingAndHDR(unittest.TestCase):
    def test_w3c_traceparent_and_critical_path(self) -> None:
        tid = "4bf92f3577b34da6a3ce929d0e0e4736"
        root = poc.Span(tid, "00f067aa0ba902b7", None, "gw", 0.0, 100.0)
        c1 = poc.Span(tid, "1111111111111111", root.span_id, "fast-cache", 5.0, 15.0)
        c2 = poc.Span(tid, "2222222222222222", root.span_id, "slow-db", 5.0, 95.0)
        parsed = poc.parse_traceparent(root.to_traceparent())
        self.assertEqual(parsed, (tid, root.span_id, "01"))
        path, dur = poc.compute_critical_path([root, c1, c2])
        self.assertEqual(path, ["gw", "slow-db"])
        self.assertAlmostEqual(dur, 100.0)

    def test_hdr_histogram_high_precision_at_p99(self) -> None:
        rng = random.Random(7)
        vals = [rng.uniform(200.0, 500.0) if i % 100 == 0 else rng.uniform(5.0, 15.0) for i in range(5000)]
        hdr = poc.HDRHistogram(max_value=10_000.0, sub_buckets_per_power=128)
        for v in vals:
            hdr.record(v)
        exact_p99 = poc.exact_percentile(vals, 99.0)
        hdr_p99 = hdr.percentile(99.0)
        rel_err = abs(hdr_p99 - exact_p99) / exact_p99
        self.assertLess(rel_err, 0.02)

    def test_critical_path_includes_sequential_children(self) -> None:
        tid = "4bf92f3577b34da6a3ce929d0e0e4736"
        root = poc.Span(tid, "00f067aa0ba902b7", None, "gw", 0.0, 100.0)
        first = poc.Span(tid, "1111111111111111", root.span_id, "first", 10.0, 60.0)
        beside = poc.Span(tid, "2222222222222222", root.span_id, "beside", 20.0, 40.0)
        second = poc.Span(tid, "3333333333333333", root.span_id, "second", 60.0, 95.0)
        late = poc.Span(tid, "4444444444444444", second.span_id, "late", 80.0, 130.0)
        spans = [root, second, beside, late, first]
        self.assertEqual(
            poc.critical_path_breakdown(spans),
            [("gw", 15.0), ("first", 50.0), ("second", 20.0), ("late", 15.0)],
        )
        self.assertEqual(poc.compute_critical_path(spans), (["gw", "first", "second", "late"], 100.0))

    def test_malformed_traceparent_rejected(self) -> None:
        good_trace, good_span = "a" * 32, "b" * 16
        for bad in (
            f"00-{'Z' * 32}-{good_span}-01",
            f"00-{'A' * 32}-{good_span}-01",
            f"00-{'0' * 32}-{good_span}-01",
            f"00-{good_trace}-{'0' * 16}-01",
            f"00-{good_trace}-{good_span}-xyz",
            f"00-{good_trace}-{good_span}-1",
            f"ff-{good_trace}-{good_span}-01",
        ):
            with self.assertRaises(ValueError, msg=bad):
                poc.parse_traceparent(bad)

    def test_p999_uses_the_exact_nearest_rank(self) -> None:
        values = [float(v) for v in range(1, 1001)]
        self.assertEqual(poc.exact_percentile(values, 99.9), 999.0)
        self.assertEqual(poc.exact_percentile(values, 100.0), 1000.0)
        self.assertEqual(poc.exact_percentile(values, 0.0), 1.0)
        hist = poc.HDRHistogram()
        for _ in range(999):
            hist.record(10.0)
        hist.record(5000.0)
        self.assertLess(hist.percentile(99.9), 11.0)


if __name__ == "__main__":
    unittest.main()
