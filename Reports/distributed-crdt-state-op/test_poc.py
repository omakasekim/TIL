"""Unit tests for Masters-Y1 Module 08: CRDTs (State, Op & Delta)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m08_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCRDTs(unittest.TestCase):
    def test_pn_counter_semilattice_laws(self) -> None:
        a = poc.PNCounter("A")
        b = poc.PNCounter("B")
        c = poc.PNCounter("C")
        a.increment(5)
        a.decrement(2)
        b.increment(3)
        c.decrement(4)

        # Commutativity
        self.assertEqual(a.merge(b).value(), b.merge(a).value())
        # Associativity
        self.assertEqual(a.merge(b.merge(c)).value(), a.merge(b).merge(c).value())
        # Idempotence
        self.assertEqual(a.merge(a).value(), a.value())
        self.assertEqual(a.merge(b).merge(c).value(), 2)

    def test_orset_add_wins_under_concurrent_partition(self) -> None:
        r1 = poc.ORSet("r1")
        r2 = poc.ORSet("r2")
        r1.add("apple")
        r2 = r2.merge(r1)

        # Partition: r1 removes "apple" while r2 concurrently re-adds "apple"
        r1.remove("apple")
        r2.add("apple")

        m1 = r1.merge(r2)
        m2 = r2.merge(r1)
        self.assertEqual(m1.elements(), m2.elements())
        self.assertIn("apple", m1.elements())

    def test_delta_state_uses_far_less_bandwidth_than_full_state(self) -> None:
        bw = poc.benchmark_bandwidth(num_replicas=5, update_counts=[20, 100], seed=9)
        self.assertLess(bw["delta_state_kb"][-1], bw["full_state_kb"][-1] * 0.25)


if __name__ == "__main__":
    unittest.main()
