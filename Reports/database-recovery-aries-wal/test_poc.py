"""Unit tests for Year 4 Module 05: ARIES WAL Recovery."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_05_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestAriesWAL(unittest.TestCase):
    def test_steal_no_force_crash_recovery_preserves_acid(self) -> None:
        eng = poc.AriesStorageEngine()
        # T1 commits (NO-FORCE: not flushed to disk)
        eng.update(1, "A", 100)
        eng.commit(1)
        # T2 modifies B and is flushed (STEAL) without committing
        eng.update(2, "B", 999)
        eng.flush_page("B")
        eng.crash()

        stats = eng.recover()
        self.assertEqual(eng.disk["A"].value, 100)
        self.assertEqual(eng.disk["B"].value, 0)
        self.assertEqual(stats["losers_aborted"], 1)

    def test_repeated_crash_during_recovery_is_idempotent(self) -> None:
        eng = poc.AriesStorageEngine()
        eng.update(1, "X", 42)
        eng.commit(1)
        eng.update(2, "X", 77)
        eng.flush_page("X")
        eng.crash()
        eng.recover()
        self.assertEqual(eng.disk["X"].value, 42)
        # Second crash + recover must yield identical state thanks to CLRs
        eng.crash()
        eng.recover()
        self.assertEqual(eng.disk["X"].value, 42)

    def test_frequent_checkpoints_reduce_recovery_scan(self) -> None:
        r_none = poc.simulate_checkpoint_interval(n_txns=120, checkpoint_every=0)
        r_freq = poc.simulate_checkpoint_interval(n_txns=120, checkpoint_every=15)
        self.assertLess(r_freq["analysis_scanned"], r_none["analysis_scanned"])
        self.assertLess(r_freq["redo_scanned"], r_none["redo_scanned"])


    def test_logged_commit_survives_a_crash_before_its_end_record(self) -> None:
        eng = poc.AriesStorageEngine()
        eng.update(1, "A", 5)
        eng.commit(1)
        self.assertEqual(eng.wal.pop().kind, "END")
        eng.crash()
        stats = eng.recover()
        self.assertEqual(eng.disk["A"].value, 5)
        self.assertEqual(stats["losers_aborted"], 0)

    def test_crash_at_every_point_of_undo(self) -> None:
        def crashed_engine() -> "poc.AriesStorageEngine":
            eng = poc.AriesStorageEngine()
            eng.update(1, "A", 10)
            eng.update(1, "B", 20)
            eng.commit(1)
            eng.update(2, "A", 11)
            eng.update(3, "C", 30)
            eng.update(2, "B", 21)
            eng.update(2, "A", 12)
            eng.flush_page("A")
            eng.crash()
            return eng

        full = crashed_engine()
        before = len(full.wal)
        full.recover()
        clrs = [r for r in full.wal if r.kind == "CLR" and r.txn_id == 2]
        self.assertEqual([r.prev_lsn for r in clrs[1:]], [r.lsn for r in clrs[:-1]])
        for cut in range(before, len(full.wal) + 1):
            eng = crashed_engine()
            eng.wal = full.wal[:cut]
            eng.next_lsn = cut + 1
            eng.recover()
            self.assertEqual([eng.disk[p].value for p in "ABC"], [10, 20, 0])
            eng.crash()
            # Every rollback ended, so the next recovery has nothing left to undo
            self.assertEqual(eng.recover()["losers_aborted"], 0)


if __name__ == "__main__":
    unittest.main()
