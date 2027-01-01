"""Unit tests for Year 4 Module 11: Decision Trees, Random Forest & GBDT."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_11_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestTreeEnsembles(unittest.TestCase):
    def test_gbdt_beats_single_cart_and_achieves_high_r2(self) -> None:
        X_tr, y_tr, X_te, y_te = poc.make_dataset(n=200, seed=42)
        dt = poc.CARTRegressor(max_depth=3)
        dt.fit(X_tr, y_tr)
        dt_mse, _ = poc.mse_and_r2(y_te, dt.predict(X_te))

        gbdt = poc.GBDTRegressor(n_estimators=25, learning_rate=0.2, max_depth=3)
        gbdt.fit(X_tr, y_tr)
        gb_mse, gb_r2 = poc.mse_and_r2(y_te, gbdt.predict(X_te))

        self.assertLess(gb_mse, dt_mse)
        self.assertGreater(gb_r2, 0.80)

    def test_random_forest_predicts_all_samples(self) -> None:
        X_tr, y_tr, X_te, y_te = poc.make_dataset(n=120, seed=7)
        rf = poc.RandomForestRegressor(n_estimators=10, max_depth=4, seed=7)
        rf.fit(X_tr, y_tr)
        preds = rf.predict(X_te)
        self.assertEqual(len(preds), len(y_te))

    def test_split_is_the_best_of_all_thresholds(self) -> None:
        def sse(ys):
            return sum((v - sum(ys) / len(ys)) ** 2 for v in ys)

        rng = random.Random(3)
        for _ in range(25):
            X = [[round(rng.uniform(0, 9), 1), rng.random()] for _ in range(60)]
            y = [rng.gauss(0, 1) + (3.0 if row[0] > 6.3 else 0.0) for row in X]
            tree = poc.CARTRegressor(max_depth=1)
            tree.fit(X, y)
            got = sum((a - b) ** 2 for a, b in zip(y, tree.predict(X)))
            best = min(
                sse([v for row, v in zip(X, y) if row[f] <= cut]) + sse([v for row, v in zip(X, y) if row[f] > cut])
                for f in (0, 1)
                for cut in sorted({row[f] for row in X})[:-1]
            )
            self.assertAlmostEqual(got, best, places=9)


if __name__ == "__main__":
    unittest.main()
