"""Unit tests for Cross-Shard Atomic Commit (2PC) vs. Sagas vs. TCC PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_cross_shard_sagas_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCrossShardCommitSagas(unittest.TestCase):
    def test_all_protocols_preserve_balance_conservation(self) -> None:
        wl = poc.generate_workload(num_txs=250, hot_ratio=0.5, abort_rate=0.25, seed=19)
        for proto in ("2PC", "Saga", "TCC"):
            res = poc.run_protocol(proto, wl)
            self.assertEqual(res["conservation_ok"], 1.0)
            self.assertGreater(res["committed"], 150)

    def test_saga_and_tcc_outperform_2pc_under_high_contention(self) -> None:
        wl = poc.generate_workload(num_txs=300, hot_ratio=0.7, abort_rate=0.15, seed=23)
        r_2pc = poc.run_protocol("2PC", wl)
        r_saga = poc.run_protocol("Saga", wl)
        r_tcc = poc.run_protocol("TCC", wl)

        self.assertGreater(r_saga["tps"], r_2pc["tps"])
        self.assertGreater(r_tcc["tps"], r_2pc["tps"])
        self.assertEqual(r_2pc["anomalies"], 0.0)
        self.assertEqual(r_tcc["anomalies"], 0.0)
        self.assertGreater(r_saga["anomalies"], 0.0)


if __name__ == "__main__":
    unittest.main()
