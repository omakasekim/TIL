"""Unit tests for MPC: Yao's Garbled Circuits (Free-XOR) & 1-out-of-2 OT."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_mpc_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestYaoGarbledCircuits(unittest.TestCase):
    def test_oblivious_transfer_selects_exact_message(self) -> None:
        rng = random.Random(11)
        m0 = b"0123456789abcdef"
        m1 = b"fedcba9876543210"
        self.assertEqual(poc.oblivious_transfer_1_of_2(m0, m1, 0, rng), m0)
        self.assertEqual(poc.oblivious_transfer_1_of_2(m0, m1, 1, rng), m1)

    def test_millionaires_protocol_all_relations(self) -> None:
        rng = random.Random(22)
        cases = [(0, 0), (15, 0), (0, 15), (7, 7), (100, 99), (99, 100), (255, 254), (42, 200)]
        for a, b in cases:
            res, classic_ct, freexor_ct = poc.run_millionaires_protocol(a, b, 8, rng)
            self.assertEqual(res, 1 if a > b else 0)
            self.assertLess(freexor_ct, classic_ct)


if __name__ == "__main__":
    unittest.main()
