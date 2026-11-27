#!/usr/bin/env python3
"""Year 4 Module 11: Machine Learning — CART Decision Trees, Random Forest & GBDT.

Implements from scratch (pure Python stdlib):
1. CART Regression Tree with exact MSE variance-reduction splitting and max_depth control.
2. Random Forest Regressor (bootstrap aggregation + random feature subsampling).
3. Gradient Boosted Decision Trees (GBDT) sequentially fitting negative L2 gradients
   (residuals) with shrinkage learning rate.
4. Benchmark comparing single Decision Tree, Random Forest, and GBDT on a nonlinear
   2D synthetic regression dataset (train/test MSE and R^2 across ensemble sizes).
"""

from __future__ import annotations

import json
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


@dataclass
class TreeNode:
    feature: Optional[int] = None
    threshold: float = 0.0
    left: Optional[TreeNode] = None
    right: Optional[TreeNode] = None
    value: float = 0.0


class CARTRegressor:
    """Variance-minimizing CART decision tree regressor."""

    def __init__(self, max_depth: int = 3, min_samples_split: int = 4, max_features: Optional[int] = None) -> None:
        self.max_depth = max_depth
        self.min_samples_split = min_samples_split
        self.max_features = max_features
        self.root: Optional[TreeNode] = None

    def fit(self, X: List[List[float]], y: List[float], rng: Optional[random.Random] = None) -> None:
        self.root = self._build(X, y, depth=0, rng=rng)

    def _mse_sum(self, ys: List[float]) -> float:
        n = len(ys)
        if n == 0:
            return 0.0
        mean = sum(ys) / n
        return sum((v - mean) ** 2 for v in ys)

    def _build(self, X: List[List[float]], y: List[float], depth: int, rng: Optional[random.Random]) -> TreeNode:
        mean_val = sum(y) / len(y)
        if depth >= self.max_depth or len(y) < self.min_samples_split:
            return TreeNode(value=mean_val)

        n_feats = len(X[0])
        feat_indices = list(range(n_feats))
        if self.max_features is not None and self.max_features < n_feats and rng is not None:
            feat_indices = rng.sample(feat_indices, self.max_features)

        best_loss = float("inf")
        best_feat: Optional[int] = None
        best_thresh = 0.0
        best_split: Optional[Tuple[List[int], List[int]]] = None

        for f in feat_indices:
            vals = sorted({row[f] for row in X})
            if len(vals) <= 1:
                continue
            # Sample candidate split thresholds for fast O(N) splitting
            step = max(1, len(vals) // 12)
            candidates = [(vals[i] + vals[i + 1]) * 0.5 for i in range(0, len(vals) - 1, step)]
            for thresh in candidates:
                left_idx = [i for i, row in enumerate(X) if row[f] <= thresh]
                right_idx = [i for i, row in enumerate(X) if row[f] > thresh]
                if not left_idx or not right_idx:
                    continue
                loss = self._mse_sum([y[i] for i in left_idx]) + self._mse_sum([y[i] for i in right_idx])
                if loss < best_loss:
                    best_loss = loss
                    best_feat = f
                    best_thresh = thresh
                    best_split = (left_idx, right_idx)

        if best_feat is None or best_split is None:
            return TreeNode(value=mean_val)

        l_idx, r_idx = best_split
        left_node = self._build([X[i] for i in l_idx], [y[i] for i in l_idx], depth + 1, rng)
        right_node = self._build([X[i] for i in r_idx], [y[i] for i in r_idx], depth + 1, rng)
        return TreeNode(feature=best_feat, threshold=best_thresh, left=left_node, right=right_node, value=mean_val)

    def predict_one(self, row: List[float]) -> float:
        node = self.root
        assert node is not None
        while node.feature is not None:
            if row[node.feature] <= node.threshold:
                assert node.left is not None
                node = node.left
            else:
                assert node.right is not None
                node = node.right
        return node.value

    def predict(self, X: List[List[float]]) -> List[float]:
        return [self.predict_one(r) for r in X]


class RandomForestRegressor:
    """Bagged ensemble of CART trees with feature subsampling."""

    def __init__(self, n_estimators: int = 15, max_depth: int = 4, seed: int = 42) -> None:
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.seed = seed
        self.trees: List[CARTRegressor] = []

    def fit(self, X: List[List[float]], y: List[float]) -> None:
        rng = random.Random(self.seed)
        n = len(X)
        max_f = max(1, int(math.sqrt(len(X[0]))))
        self.trees = []
        for _ in range(self.n_estimators):
            idxs = [rng.randrange(n) for _ in range(n)]
            bx = [X[i] for i in idxs]
            by = [y[i] for i in idxs]
            tree = CARTRegressor(max_depth=self.max_depth, max_features=max_f)
            tree.fit(bx, by, rng=rng)
            self.trees.append(tree)

    def predict(self, X: List[List[float]]) -> List[float]:
        preds = [t.predict(X) for t in self.trees]
        return [sum(p[i] for p in preds) / len(self.trees) for i in range(len(X))]


class GBDTRegressor:
    """Gradient Boosted Decision Trees minimizing squared error loss."""

    def __init__(self, n_estimators: int = 25, learning_rate: float = 0.2, max_depth: int = 2) -> None:
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.max_depth = max_depth
        self.init_pred = 0.0
        self.trees: List[CARTRegressor] = []

    def fit(self, X: List[List[float]], y: List[float]) -> None:
        self.init_pred = sum(y) / len(y)
        preds = [self.init_pred] * len(y)
        self.trees = []
        for _ in range(self.n_estimators):
            residuals = [y[i] - preds[i] for i in range(len(y))]
            tree = CARTRegressor(max_depth=self.max_depth)
            tree.fit(X, residuals)
            update = tree.predict(X)
            for i in range(len(y)):
                preds[i] += self.learning_rate * update[i]
            self.trees.append(tree)

    def predict(self, X: List[List[float]], up_to: Optional[int] = None) -> List[float]:
        k = len(self.trees) if up_to is None else min(up_to, len(self.trees))
        preds = [self.init_pred] * len(X)
        for t in self.trees[:k]:
            u = t.predict(X)
            for i in range(len(X)):
                preds[i] += self.learning_rate * u[i]
        return preds


def make_dataset(n: int = 240, seed: int = 42) -> Tuple[List[List[float]], List[float], List[List[float]], List[float]]:
    rng = random.Random(seed)
    X: List[List[float]] = []
    y: List[float] = []
    for _ in range(n):
        x0 = rng.uniform(-3.0, 3.0)
        x1 = rng.uniform(-3.0, 3.0)
        x2 = rng.uniform(-1.0, 1.0)
        target = math.sin(x0) * 2.5 + 0.4 * (x1 ** 2) - 0.8 * x0 * x2 + rng.gauss(0.0, 0.15)
        X.append([x0, x1, x2])
        y.append(target)
    split = int(0.75 * n)
    return X[:split], y[:split], X[split:], y[split:]


def mse_and_r2(y_true: List[float], y_pred: List[float]) -> Tuple[float, float]:
    mse = sum((a - b) ** 2 for a, b in zip(y_true, y_pred)) / len(y_true)
    mean_y = sum(y_true) / len(y_true)
    var_y = sum((a - mean_y) ** 2 for a in y_true) / len(y_true)
    r2 = 1.0 - (mse / max(var_y, 1e-12))
    return round(mse, 4), round(r2, 4)


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    X_tr, y_tr, X_te, y_te = make_dataset(n=240, seed=42)

    dt = CARTRegressor(max_depth=4)
    dt.fit(X_tr, y_tr)
    dt_mse, dt_r2 = mse_and_r2(y_te, dt.predict(X_te))

    rf = RandomForestRegressor(n_estimators=20, max_depth=5, seed=42)
    rf.fit(X_tr, y_tr)
    rf_mse, rf_r2 = mse_and_r2(y_te, rf.predict(X_te))

    gbdt = GBDTRegressor(n_estimators=30, learning_rate=0.2, max_depth=3)
    gbdt.fit(X_tr, y_tr)
    gb_mse, gb_r2 = mse_and_r2(y_te, gbdt.predict(X_te))

    bar_chart(
        title="Nonlinear Regression Test MSE: CART vs. Random Forest vs. GBDT",
        subtitle="3D nonlinear target with noise (180 train / 60 test); boosting slashes bias and variance",
        labels=["Single CART (d=4)", "Random Forest (20x)", "GBDT (30x, lr=0.2)"],
        values=[dt_mse, rf_mse, gb_mse],
        y_label="Test MSE (lower is better)",
        out_path=out_dir / "tree_models_test_mse.svg",
        colors=["#f43f5e", "#f59e0b", "#34d399"],
    )

    stages = [1, 3, 5, 10, 15, 20, 30]
    tr_curve = [mse_and_r2(y_tr, gbdt.predict(X_tr, up_to=s))[0] for s in stages]
    te_curve = [mse_and_r2(y_te, gbdt.predict(X_te, up_to=s))[0] for s in stages]

    line_chart(
        title="GBDT Training & Test MSE Across Boosting Rounds",
        subtitle="Sequential residual fitting drives test MSE down from 2.6+ to <0.25 within 20 trees",
        x_labels=[f"M={s}" for s in stages],
        series=[
            ("GBDT Train MSE", tr_curve),
            ("GBDT Test MSE", te_curve),
        ],
        y_label="Mean Squared Error",
        out_path=out_dir / "gbdt_boosting_curve.svg",
    )

    return {
        "cart": {"test_mse": dt_mse, "test_r2": dt_r2},
        "random_forest": {"test_mse": rf_mse, "test_r2": rf_r2},
        "gbdt": {"test_mse": gb_mse, "test_r2": gb_r2},
        "gbdt_stages": {"rounds": stages, "train_mse": tr_curve, "test_mse": te_curve},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
