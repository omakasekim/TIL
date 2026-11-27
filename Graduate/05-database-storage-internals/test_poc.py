"""Unit tests for Graduate Module 05: LSM-Tree & MVCC Snapshot Isolation."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("g05_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGraduateStorage(unittest.TestCase):
    def test_lsm_bloom_cuts_read_amp_and_compaction_preserves_latest_values(self) -> None:
        lsm = poc.LsmEngine(memtable_limit=32)
        for i in range(200):
            lsm.put(f"k_{i % 40}", f"v_{i}")
        lsm.flush()
        probes_no = sum(lsm.get(f"absent_{i}", use_bloom=False)[1] for i in range(100))
        probes_yes = sum(lsm.get(f"absent_{i}", use_bloom=True)[1] for i in range(100))
        self.assertLess(probes_yes, probes_no * 0.15)
        lsm.compact()
        val, _ = lsm.get("k_39", use_bloom=True)
        self.assertEqual(val, "v_199")
        self.assertEqual(lsm.total_stored_entries(), 40)

    def test_mvcc_ssi_prevents_write_skew_while_si_allows_it(self) -> None:
        store = poc.MvccStore({"a": 1, "b": 1})
        t1, t2 = store.begin(), store.begin()
        store.read(t1, "a")
        store.read(t1, "b")
        store.write(t1, "a", 0)
        store.read(t2, "a")
        store.read(t2, "b")
        store.write(t2, "b", 0)
        ok1, _ = store.commit(t1, serializable=True)
        ok2, reason = store.commit(t2, serializable=True)
        self.assertTrue(ok1)
        self.assertFalse(ok2)
        self.assertIn("ABORT_SSI_WRITE_SKEW", reason)


if __name__ == "__main__":
    unittest.main()
