"""Unit tests for Masters-Y1 Module 16: CFI, Shadow Stack & ROP Defense."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m16_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCFIShadowStack(unittest.TestCase):
    def test_shadow_stack_blocks_call_preceded_rop(self) -> None:
        atk = poc.AttackCase("cross_ret", "rop_call_preceded", 0x2010, expected_ret=0x1014)
        self.assertFalse(poc.evaluate_policy("coarse_cfi", atk))
        self.assertTrue(poc.evaluate_policy("fine_cfi_shadow_stack", atk))

    def test_fine_fwd_cfi_blocks_type_confusion(self) -> None:
        atk = poc.AttackCase("type_conf", "fwd_wrong_sig", 0x2000, expected_sig="int(char*)")
        self.assertFalse(poc.evaluate_policy("coarse_cfi", atk))
        self.assertTrue(poc.evaluate_policy("fine_fwd_cfi", atk))
        self.assertTrue(poc.evaluate_policy("fine_cfi_shadow_stack", atk))

    def test_full_suite_monotonic_defense_strength(self) -> None:
        suite = poc.build_attack_suite()
        counts = [
            sum(1 for a in suite if poc.evaluate_policy(pol, a))
            for pol in ("unprotected", "coarse_cfi", "fine_fwd_cfi", "fine_cfi_shadow_stack")
        ]
        self.assertEqual(counts[0], 0)
        self.assertLess(counts[1], counts[2])
        self.assertLess(counts[2], counts[3])
        self.assertEqual(counts[3], len(suite))


if __name__ == "__main__":
    unittest.main()
