"""Unit tests for Masters-Y1 Module 12: Distributed Transactions (2PC, 3PC & Saga)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m12_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestDistributedTx(unittest.TestCase):
    def test_2pc_atomic_abort_and_blocking_on_crash(self) -> None:
        aborted = poc.run_2pc(4, abort_ids={2})
        self.assertEqual(aborted.outcome, "ABORTED")
        self.assertEqual(aborted.blocked_participants, 0)

        blocked = poc.run_2pc(5, coord_crash_after_prepare=True)
        self.assertEqual(blocked.outcome, "BLOCKED")
        self.assertEqual(blocked.blocked_participants, 5)

    def test_3pc_non_blocking_recovery_from_precommit(self) -> None:
        res = poc.run_3pc(5, coord_crash_after_precommit=True)
        self.assertEqual(res.outcome, "COMMITTED")
        self.assertEqual(res.blocked_participants, 0)

    def test_saga_compensates_exact_prefix_on_failure(self) -> None:
        res = poc.run_saga(6, fail_at_step=4)
        self.assertEqual(res.outcome, "COMPENSATED")
        self.assertEqual(res.compensations_run, 4)
        self.assertEqual(res.blocked_participants, 0)


    def test_2pc_crash_blocks_only_participants_that_voted_yes(self) -> None:
        some = poc.run_2pc(4, abort_ids={0, 2}, coord_crash_after_prepare=True)
        self.assertEqual((some.outcome, some.blocked_participants), ("BLOCKED", 2))
        none = poc.run_2pc(3, abort_ids={0, 1, 2}, coord_crash_after_prepare=True)
        self.assertEqual((none.outcome, none.blocked_participants), ("ABORTED", 0))


if __name__ == "__main__":
    unittest.main()
