"""Unit tests for Circle STARKs over Mersenne-31."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("zk_circle_stark_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCircleStarkM31(unittest.TestCase):
    def test_circle_generator_order_and_conjugate_coset(self) -> None:
        self.assertTrue(poc.CIRCLE_GEN.is_on_circle())
        # G^(2^30) must be (-1, 0), G^(2^31) must be (1, 0)
        half = poc.CIRCLE_GEN.pow(1 << 30)
        self.assertEqual(half, poc.CirclePoint(poc.M31 - 1, 0))
        self.assertEqual(half.double(), poc.CirclePoint(1, 0))

        dom = poc.standard_coset(4)
        self.assertEqual(len(dom), 16)
        for i in range(8):
            self.assertEqual(dom[i].x, dom[15 - i].x)
            self.assertEqual((dom[i].y + dom[15 - i].y) % poc.M31, 0)

    def test_circle_fft_matches_naive_and_inverts_exactly(self) -> None:
        rng = random.Random(99)
        for log_n in (3, 4, 5, 6):
            n = 1 << log_n
            dom = poc.standard_coset(log_n)
            coeffs = [rng.randrange(poc.M31) for _ in range(n)]
            fast = poc.circle_fft_eval(coeffs, dom)
            slow = poc.naive_circle_eval(coeffs, dom)
            self.assertEqual(fast, slow)
            recovered = poc.circle_fft_interp(fast, dom)
            self.assertEqual(recovered, coeffs)


if __name__ == "__main__":
    unittest.main()
