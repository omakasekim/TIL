"""Unit tests for Year 4 Module 11: Decision Trees, Random Forest & GBDT."""

from __future__ import annotations

import importlib.util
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


if __name__ == "__main__":
    unittest.main()
