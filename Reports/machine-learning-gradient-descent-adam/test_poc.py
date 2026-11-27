"""Unit tests for Year 4 Module 10: Gradient Descent & Adam."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_10_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestOptimizers(unittest.TestCase):
    def test_adam_converges_faster_than_sgd_on_ill_conditioned_bowl(self) -> None:
        sgd = poc.optimize("sgd", poc.quad_loss_grad, [4.0, 2.0], lr=0.035, steps=150, tol=1e-3)
        adam = poc.optimize("adam", poc.quad_loss_grad, [4.0, 2.0], lr=0.25, steps=150, tol=1e-3)
        self.assertLess(adam["converged_step"], sgd["converged_step"])
        self.assertLess(adam["final_loss"], 1e-4)

    def test_adam_solves_rosenbrock_valley(self) -> None:
        res = poc.optimize("adam", poc.rosenbrock_loss_grad, [-1.2, 1.0], lr=0.05, steps=1500, tol=1e-3)
        self.assertLess(res["final_loss"], 1e-3)


if __name__ == "__main__":
    unittest.main()
