"""Unit tests for Classic McEliece / Binary Goppa Syndrome Decoding."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("pqc_mceliece_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMcElieceGoppa(unittest.TestCase):
    def test_gf2m_field_inverse_and_mul(self) -> None:
        for a in range(1, poc.Q_SIZE):
            self.assertEqual(poc.GF.mul(a, poc.GF.inv(a)), 1)

    def test_patterson_recovers_all_weight_t_errors(self) -> None:
        rng = random.Random(77)
        for t in (2, 4, 6):
            kp = poc.keygen_mceliece(t, rng)
            for _ in range(5):
                errs = sorted(rng.sample(range(kp.n), t))
                syn = poc.niederreiter_encrypt(kp, errs)
                dec = poc.algebraic_decode_goppa(kp, syn)
                self.assertEqual(dec, errs)


if __name__ == "__main__":
    unittest.main()
