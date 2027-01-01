"""Unit tests for Distributed Deterministic Databases (Calvin vs. 2PL+2PC)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_calvin_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCalvinDatabase(unittest.TestCase):
    def test_calvin_replica_determinism_and_conservation(self) -> None:
        rng = random.Random(55)
        txns = poc.generate_workload(200, 32, 0.7, rng)
        s1, ab1, rtt1 = poc.execute_calvin(txns, 32, 4)
        s2, ab2, _ = poc.execute_calvin(txns, 32, 4)
        self.assertEqual(s1, s2)
        self.assertEqual(ab1, 0)
        self.assertEqual(ab2, 0)
        self.assertEqual(sum(s1.values()), 32 * 10_000)

        _, ab_2pl, rtt_2pl = poc.execute_2pl_2pc(txns, 32, 4)
        self.assertGreater(ab_2pl, 0)
        self.assertLess(rtt1, rtt_2pl)


    def test_2pl_retries_aborted_transactions_until_all_commit(self) -> None:
        for skew in (0.0, 0.8):
            txns = poc.generate_workload(200, 32, skew, random.Random(3))
            calvin, _, _ = poc.execute_calvin(txns, 32, 4)
            locking, aborts, _ = poc.execute_2pl_2pc(txns, 32, 4)
            self.assertGreater(aborts, 0)
            self.assertEqual(locking, calvin)


if __name__ == "__main__":
    unittest.main()
