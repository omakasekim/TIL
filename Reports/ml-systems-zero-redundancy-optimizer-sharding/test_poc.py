"""Unit tests for ZeRO Stages 1/2/3 Memory Sharding PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_zero_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestZeROSharding(unittest.TestCase):
    def test_exact_numerical_equivalence_and_monotonic_memory_reduction(self) -> None:
        w0, m0, c0 = poc.simulate_distributed_adamw(0, n_gpus=4, n_params=64, n_steps=5)
        w1, m1, c1 = poc.simulate_distributed_adamw(1, n_gpus=4, n_params=64, n_steps=5)
        w2, m2, c2 = poc.simulate_distributed_adamw(2, n_gpus=4, n_params=64, n_steps=5)
        w3, m3, c3 = poc.simulate_distributed_adamw(3, n_gpus=4, n_params=64, n_steps=5)

        for w in (w1, w2, w3):
            for a, b in zip(w0, w):
                self.assertAlmostEqual(a, b, places=12)

        self.assertGreater(m0, m1)
        self.assertGreater(m1, m2)
        self.assertGreater(m2, m3)
        self.assertEqual(c0, c1)
        self.assertEqual(c1, c2)
        self.assertGreater(c3, c2)


if __name__ == "__main__":
    unittest.main()
