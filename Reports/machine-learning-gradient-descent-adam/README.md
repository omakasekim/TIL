# Machine Learning Optimization: SGD, Momentum, RMSProp & Adam

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

First-order gradient optimization on deep neural networks must navigate ill-conditioned loss landscapes where curvature varies by orders of magnitude across coordinates (narrow valleys). This module implements and benchmarks four foundational optimizers from scratch:

1. **Vanilla Gradient Descent (SGD):** Steps along $-\eta \nabla f(x)$, oscillating wildly along high-curvature axes if $\eta$ is large or crawling along flat directions if $\eta$ is small.
2. **Heavy-Ball Momentum:** Accumulates an exponentially decaying velocity $v_t = \beta_1 v_{t-1} + g_t$ to dampen orthogonal oscillations and accelerate along persistent valleys.
3. **RMSProp:** Normalizes each coordinate by the square root of its running squared gradient $s_t = \rho s_{t-1} + (1-\rho) g_t^2$.
4. **Adam:** Combines first-moment momentum ($v_t$) and second-moment adaptive scaling ($s_t$) with zero-initialization bias correction ($\hat{v}_t = v_t / (1 - \beta_1^t)$, $\hat{s}_t = s_t / (1 - \beta_2^t)$).

```mermaid
flowchart LR
    G["Gradient g_t = ∇f(x_t)"] --> M1["1st Moment v_t (Momentum)"]
    G --> M2["2nd Moment s_t (Variance)"]
    M1 --> BC1["Bias Correction v_hat_t"]
    M2 --> BC2["Bias Correction s_hat_t"]
    BC1 --> Upd["x_{t+1} = x_t - lr * v_hat / (sqrt(s_hat) + eps)"]
    BC2 --> Upd
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Evaluates `sgd`, `momentum`, `rmsprop`, and `adam` on an ill-conditioned quadratic bowl ($\kappa = 50$, 150 steps), and `sgd` and `adam` on the non-convex 2D Rosenbrock banana valley ($f(x, y) = (1-x)^2 + 100(y-x^2)^2$, 1,500 steps).
- [`test_poc.py`](test_poc.py): Verifies Adam converges faster than SGD on the ill-conditioned bowl and reaches `< 1e-3` loss on the Rosenbrock valley.

```bash
uv run --python 3.12 python -W error Reports/machine-learning-gradient-descent-adam/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/machine-learning-gradient-descent-adam -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Ill-Conditioned Quadratic ($\kappa = 50$, 150 Steps)

| Optimizer | Steps to Loss $< 10^{-3}$ | Final Loss | Final Point $(x_0, x_1)$ |
| :--- | ---: | ---: | :--- |
| SGD ($\eta = 0.035$) | 128 | 0.000183 | `(0.0191, 0.0)` |
| Momentum ($\eta = 0.015$) | 74 | 0.000016 | `(-0.0008, 0.0008)` |
| RMSProp ($\eta = 0.15$) | **39** | 0.184068 | `(0.0945, -0.0848)` |
| **Adam ($\eta = 0.25$)** | 73 | **0.000012** | `(-0.0004, -0.0007)` |

The step count is the first time the loss drops below $10^{-3}$. RMSProp gets there first but does not stay: with a constant step size it keeps jumping across the steep axis and ends at a loss of 0.18. Adam and Momentum take about 74 steps and do settle; SGD needs 128.

### 3.2 Non-Convex Rosenbrock Valley (1,500 Steps)

| Optimizer | Final Loss | Converged Step ($< 10^{-3}$) | Final Point $(x, y)$ |
| :--- | ---: | ---: | :--- |
| SGD ($\eta = 0.001$) | 0.160932 | >1,500 | `(0.5993, 0.3572)` |
| **Adam ($\eta = 0.05$)** | **0.000012** | **1,091** | `(0.9965, 0.9931)` |

![Quadratic Convergence Trajectory](charts/quadratic_convergence.svg)

![Iterations to Converge](charts/iterations_to_converge.svg)
