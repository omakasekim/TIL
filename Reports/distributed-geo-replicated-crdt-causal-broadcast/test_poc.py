"""Unit tests for Geo-Replicated OR-Set CRDT over Causal Stable Broadcast."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("dist_crdt_causal_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGeoCausalCRDT(unittest.TestCase):
    def test_causal_buffer_enforces_order_and_sec_convergence(self) -> None:
        replicas, _, stats = poc.simulate_geo_cluster(num_ops=200, enable_gc=True, seed=7)
        expected = replicas[0].elements()
        for r in replicas:
            self.assertEqual(r.elements(), expected)
            self.assertEqual(len(r.holdback), 0)
        self.assertGreater(stats["total_out_of_order_buffered"], 0)

    def test_causal_stability_gc_reduces_tombstone_footprint(self) -> None:
        _, _, no_gc = poc.simulate_geo_cluster(num_ops=250, enable_gc=False, seed=11)
        _, _, with_gc = poc.simulate_geo_cluster(num_ops=250, enable_gc=True, seed=11)
        self.assertLess(with_gc["final_avg_tombstones"], no_gc["final_avg_tombstones"])
        self.assertGreater(with_gc["total_gc_reclaimed"], 0)


if __name__ == "__main__":
    unittest.main()
