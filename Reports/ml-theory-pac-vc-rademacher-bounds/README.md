# ML Theory: PAC Learning, VC-Dimension vs. Empirical Rademacher Complexity

> **Level:** PhD Year 1

## 1. Technical Overview

Statistical Learning Theory bounds the **generalization gap** $|\text{err}_{\text{test}}(h) - \text{err}_{\text{train}}(h)|$ uniformly over a hypothesis class $\mathcal{H}$:

- **VC-Dimension PAC Bound:** Distribution-free combinatorial bound scaling with the Vapnik-Chervonenkis dimension $d_{\text{VC}} = d + 1$ for halfspaces in $\mathbb{R}^d$:
  $$\epsilon_{\text{VC}}(m, d, \delta) = \sqrt{\frac{8(d+1)\ln\!\left(\frac{2em}{d+1}\right) + 8\ln(4/\delta)}{m}}$$
  Because it depends on $\sqrt{d/m}$, the VC bound grows vacuous in high dimensions.
- **Empirical Rademacher Complexity Bound:** Data-dependent measure of how well $\mathcal{H}$ correlates with random Rademacher signs $\sigma_i \in \{\pm 1\}$. For norm-bounded linear predictors $\|w\|_2 \le B$ on unit-sphere data $\|x_i\|_2 = 1$, the supremum evaluates in closed form:
  $$\hat{\mathfrak{R}}_S(\mathcal{H}) = \frac{B}{m}\,\mathbb{E}_\sigma\!\left[\left\|\sum_{i=1}^m \sigma_i x_i\right\|_2\right], \qquad \epsilon_{\text{Rad}} = 2\hat{\mathfrak{R}}_S(\mathcal{H}) + 3\sqrt{\frac{\ln(2/\delta)}{2m}}$$
  This bound is **3–4x tighter** than VC and completely **dimension-independent** ($O(1/\sqrt{m})$ regardless of $d$).

```mermaid
flowchart LR
    Data["Sample S = {(x_i, y_i)} on Unit Sphere S^{d-1}"] --> ERM["Averaged Perceptron ERM"]
    Data --> VC["VC Bound: O(sqrt(d log m / m))"]
    Data --> Rad["Empirical Rademacher: O(B*R / sqrt(m))"]
    ERM --> Gap["Empirical Gap |err_test - err_train|"]
    Gap -->|"<= Rad <= VC"| Verify["Tighter Dimension-Free Generalization Guarantee"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-theory-pac-vc-rademacher-bounds/poc.py
python3 -W error -m unittest discover -s Reports/ml-theory-pac-vc-rademacher-bounds -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Sample Size Scaling (`d = 8`, `δ = 0.05`)

| Sample Size `m` | Empirical Gap | Rademacher Bound | VC-Dimension Bound |
| :--- | ---: | ---: | ---: |
| `m = 100` | 0.0135 | **0.5953** | 1.8175 |
| `m = 250` | 0.0200 | **0.3788** | 1.2591 |
| `m = 500` | 0.0065 | **0.2634** | 0.9447 |
| `m = 1,000` | 0.0080 | **0.1876** | 0.7044 |
| `m = 2,000` | 0.0020 | **0.1326** | 0.5225 |

### 3.2 Dimension Dependence at `m = 500` (`||x||_2 = 1`, `||w||_2 = 1`)

| Ambient Dimension `d` | Rademacher Bound `O(1)` | VC-Dimension Bound `O(sqrt(d))` |
| :--- | ---: | ---: |
| `d = 2` | **0.261** | 0.630 |
| `d = 8` | **0.269** | 0.945 |
| `d = 16` | **0.268** | 1.204 |
| `d = 32` | **0.270** | 1.549 |

![PAC VC vs Rademacher Sample Scaling](charts/pac_vc_vs_rademacher_m.svg)

![VC vs Rademacher Dimension Dependence](charts/vc_vs_rademacher_dim.svg)
