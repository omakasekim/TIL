"""Unit tests for Smart Contract Symbolic Reentrancy Verification PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_reentrancy_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSymbolicReentrancy(unittest.TestCase):
    def test_detects_dao_reentrancy_exploit(self) -> None:
        res = poc.symbolic_analyze_reentrancy(
            "DAO", poc.make_vulnerable_dao_vault(), contract_eth=100, attacker_deposit=20, max_reentry_depth=4
        )
        self.assertTrue(res.vulnerable)
        self.assertEqual(res.max_stolen_eth, 100)
        self.assertGreater(len(res.exploit_trace), 0)

    def test_cei_and_mutex_contracts_verified_safe(self) -> None:
        res_cei = poc.symbolic_analyze_reentrancy(
            "CEI", poc.make_cei_vault(), contract_eth=100, attacker_deposit=20, max_reentry_depth=4
        )
        res_mtx = poc.symbolic_analyze_reentrancy(
            "Mutex", poc.make_mutex_guard_vault(), contract_eth=100, attacker_deposit=20, max_reentry_depth=4
        )
        self.assertFalse(res_cei.vulnerable)
        self.assertEqual(res_cei.max_stolen_eth, 20)
        self.assertFalse(res_mtx.vulnerable)
        self.assertEqual(res_mtx.max_stolen_eth, 20)


if __name__ == "__main__":
    unittest.main()
