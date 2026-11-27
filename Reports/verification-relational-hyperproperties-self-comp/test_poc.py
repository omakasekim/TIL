"""Unit tests for Relational Verification & Hyperproperties via Self-Composition PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_relational_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRelationalHyperproperties(unittest.TestCase):
    def test_constant_time_modexp_passes_and_vuln_fails(self) -> None:
        r_vuln = poc.verify_2safety_self_composition("vuln", poc.prog_vuln_modexp, [3, 5], n_bits=4)
        r_ct = poc.verify_2safety_self_composition("ct", poc.prog_ct_modexp, [3, 5], n_bits=4)
        self.assertFalse(r_vuln.constant_time_holds)
        self.assertTrue(r_ct.constant_time_holds)
        # Functional equivalence: both compute identical modular exponentiation
        for h in range(16):
            self.assertEqual(
                poc.prog_vuln_modexp(3, h, 17, 4).public_out,
                poc.prog_ct_modexp(3, h, 17, 4).public_out,
            )

    def test_implicit_leak_fails_non_interference(self) -> None:
        r_leak = poc.verify_2safety_self_composition("leak", poc.prog_implicit_flow_leak, [2, 3], n_bits=4)
        r_safe = poc.verify_2safety_self_composition("safe", poc.prog_sanitized_noninterference, [2, 3], n_bits=4)
        self.assertFalse(r_leak.non_interference_holds)
        self.assertTrue(r_safe.non_interference_holds)
        self.assertTrue(r_safe.constant_time_holds)


if __name__ == "__main__":
    unittest.main()
