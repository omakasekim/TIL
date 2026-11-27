# ML Theory: Neural Tangent Kernel (NTK) Infinite-Width Limit & Lazy Training

> **Level:** PhD Year 1

## 1. Technical Overview

The **Neural Tangent Kernel (NTK)** (Jacot et al., 2018) explains why overparameterized neural networks trained by gradient descent converge to global minima with predictable kernel dynamics:

- **Finite-Width Empirical NTK:** For a 2-layer ReLU MLP in NTK parameterization $f_\theta(x) = \frac{1}{\sqrt{m}} \sum_{r=1}^m a_r \text{ReLU}(w_r^\top x)$, the empirical kernel is $\Theta_m(t)_{ij} = \langle \nabla_\theta f_{\theta(t)}(x_i), \nabla_\theta f_{\theta(t)}(x_j) \rangle$.
- **Infinite-Width Concentration ($m \to \infty$):** At initialization, $\Theta_m(0)$ concentrates at rate $O(1/\sqrt{m})$ around the deterministic closed-form ReLU NTK on unit-sphere inputs ($\rho = \langle x, x' \rangle$):
  $$\Theta_\infty(x, x') = \frac{1}{2\pi}\left[2\rho(\pi - \arccos\rho) + \sqrt{1 - \rho^2}\right]$$
- **Lazy Training Regime:** As width $m$ grows, each parameter moves by $O(1/\sqrt{m})$ during gradient descent, so the relative kernel drift $\|\Theta_m(T) - \Theta_m(0)\|_F / \|\Theta_m(0)\|_F$ vanishes — reducing nonlinear deep learning dynamics to linear kernel ridge regression under $\Theta_\infty$.

```mermaid
flowchart LR
    Init["2-Layer ReLU MLP (NTK 1/sqrt(m) Init)"] --> Emp0["Empirical NTK Theta_m(0)"]
    Emp0 -->|"m -> inf: O(1/sqrt(m)) Error"| Inf["Analytic Infinite-Width NTK Theta_inf"]
    Init --> GD["25 Steps Full-Batch Gradient Descent"]
    GD --> EmpT["Empirical NTK Theta_m(T)"]
    EmpT -->|"Relative Drift -> 0"| Lazy["Lazy Training Regime (Fixed Kernel Dynamics)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-theory-neural-tangent-kernel-ntk/poc.py
python3 -W error -m unittest discover -s Reports/ml-theory-neural-tangent-kernel-ntk -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Convergence to $\Theta_\infty$ & Lazy-Training Kernel Drift Across Network Widths

| Hidden Width `m` | Init Error to $\Theta_\infty$ | Kernel Drift (25 GD Steps) | Loss Start | Loss End |
| :--- | ---: | ---: | ---: | ---: |
| `m = 16` | 0.3917 | 0.1801 | 0.4038 | 0.1067 |
| `m = 64` | 0.1739 | 0.0668 | 0.5435 | 0.0872 |
| `m = 256` | 0.0975 | 0.0240 | 0.6687 | 0.0979 |
| `m = 1,024` | **0.0617** | **0.0061** | 0.2478 | 0.0402 |

Increasing width from `m = 16` to `m = 1,024` cuts initialization error to $\Theta_\infty$ by **6.3x** and collapses gradient-descent kernel drift by **29.5x** (from 18.01% down to 0.61%).

![NTK Width Convergence](charts/ntk_width_convergence.svg)

![NTK Lazy Training Drift](charts/ntk_lazy_training_drift.svg)
