# Machine Learning: CART Decision Trees, Random Forests & Gradient Boosted Trees (GBDT)

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Tree ensembles dominate tabular machine learning by combining weak axis-aligned decision trees through two distinct bias–variance reduction strategies:

1. **CART Regression Tree:** Recursively partitions feature space to minimize sum of squared errors (variance reduction), testing every boundary between distinct feature values. Shallow trees underfit (high bias); deep trees overfit (high variance).
2. **Random Forest (Bagging + Feature Subsampling):** Trains $M$ independent deep trees on bootstrap resamples with random feature subsets ($\sqrt{d}$), averaging predictions to cancel variance without increasing bias.
3. **Gradient Boosted Decision Trees (GBDT):** Trains shallow trees sequentially, where tree $m$ fits the negative gradient of the loss with respect to the current ensemble (for L2 loss, the residual $r_i^{(m)} = y_i - \hat{y}_i^{(m-1)}$), updating $\hat{y} \leftarrow \hat{y} + \eta h_m(x)$.

```mermaid
flowchart LR
    D["Training Data (X, y)"] --> F0["Initial Prediction F_0 = mean(y)"]
    F0 --> Res["Compute Negative Gradient r_m = y - F_{m-1}(X)"]
    Res --> Tree["Fit Shallow CART h_m(X) to r_m"]
    Tree --> Upd["F_m(X) = F_{m-1}(X) + lr * h_m(X)"]
    Upd -->|"Repeat M rounds"| Res
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements `CARTRegressor`, `RandomForestRegressor`, and `GBDTRegressor` in pure Python and benchmarks them on a 3D nonlinear regression dataset ($y = 2.5\sin(x_0) + 0.4x_1^2 - 0.8x_0 x_2 + \epsilon$, 180 train / 60 test).
- [`test_poc.py`](test_poc.py): Verifies GBDT outperforms a single CART tree and achieves $R^2 > 0.80$, and validates Random Forest prediction shapes.

```bash
uv run --python 3.12 python -W error Reports/machine-learning-decision-trees-gbdt/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/machine-learning-decision-trees-gbdt -v
```

---

## 3. Benchmark Results & Visual Analysis

| Model | Hyperparameters | Test MSE | Test $R^2$ |
| :--- | :--- | ---: | ---: |
| Single CART Tree | `max_depth=4` | 1.1501 | 0.7077 |
| Random Forest | `20 trees, max_depth=5` | 0.7413 | 0.8116 |
| **GBDT** | `30 trees, max_depth=3, lr=0.2` | **0.2574** | **0.9346** |

GBDT reduces test MSE by **4.47× vs. a single CART tree** and **2.88× vs. Random Forest**, driving test $R^2$ from `0.7077` to `0.9346` over 30 boosting rounds.

![Tree Models Test MSE](charts/tree_models_test_mse.svg)

![GBDT Boosting Curve](charts/gbdt_boosting_curve.svg)
