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


    def _transfer(self, tx_id: int, src: int, dst: int, abort: bool = False) -> "poc.CrossShardTx":
        return poc.CrossShardTx(tx_id, src, 0, dst, 0, amount=10, inject_dst_abort=abort)

    def test_anomaly_needs_another_transaction_on_the_half_done_account(self) -> None:
        # Three transfers that share no account: nobody can see a half-done state
        apart = [self._transfer(0, 0, 1), self._transfer(1, 2, 3, abort=True), self._transfer(2, 4, 5)]
        self.assertEqual(poc.run_protocol("Saga", apart)["anomalies"], 0.0)
        # The second transfer uses account 0 while the first is still on its way to shard 1
        shared = [self._transfer(0, 0, 1), self._transfer(1, 0, 2)]
        self.assertEqual(poc.run_protocol("Saga", shared)["anomalies"], 1.0)

    def test_throughput_uses_the_time_of_the_last_finish(self) -> None:
        # One 2PC transfer takes 2 * 4.0 + 2 * 0.8 = 9.6 ms from its arrival at 0
        self.assertEqual(poc.run_protocol("2PC", [self._transfer(0, 0, 1)])["tps"], round(1000 / 9.6, 1))


if __name__ == "__main__":
    unittest.main()
