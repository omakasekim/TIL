"""Unit tests for Mechanistic Interpretability of Grokking & Weight Decay."""

from __future__ import annotations

import importlib.util
import math
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("ml_grokking_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMechanisticGrokking(unittest.TestCase):
    def test_weight_decay_generalizes_and_shrinks_norm_vs_memorization(self) -> None:
        train_data, val_data = poc.make_mod_add_dataset(poc.PRIME_P, train_frac=0.65, seed=2026)
        hist_no_wd = poc.train_modular_mlp(
            train_data, val_data, hidden_dim=40, weight_decay=0.0, lr=0.025, epochs=320, seed=2026
        )
        hist_wd = poc.train_modular_mlp(
            train_data, val_data, hidden_dim=40, weight_decay=2.0, lr=0.025, epochs=320, seed=2026
        )
        self.assertGreaterEqual(hist_wd.train_acc[-1], 95.0)
        self.assertGreaterEqual(hist_wd.val_acc[-1], 90.0)
        self.assertGreater(hist_wd.val_acc[-1], hist_no_wd.val_acc[-1] + 20.0)
        self.assertLess(hist_wd.weight_norm[-1], hist_no_wd.weight_norm[-1])
        # Fourier energy must sum to ~100%
        self.assertAlmostEqual(sum(hist_wd.fourier_energy), 100.0, delta=0.5)

    def test_neuron_concentration_measures_single_frequency_neurons(self) -> None:
        p = poc.PRIME_P
        pure = [[math.cos(2.0 * math.pi * k * a / p + 0.3) for k in (1, 2, 5)] for a in range(p)]
        self.assertAlmostEqual(poc.neuron_frequency_concentration(pure, p), 100.0, delta=0.1)
        # A single spike has the same energy at every frequency: 100 / 6 percent each.
        spike = [[1.0 if a == 4 else 0.0] for a in range(p)]
        self.assertAlmostEqual(poc.neuron_frequency_concentration(spike, p), 100.0 / 6.0, delta=0.1)


if __name__ == "__main__":
    unittest.main()
