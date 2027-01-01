# ML Theory: PAC Learning, VC-Dimension vs. Empirical Rademacher Complexity

> **Level:** PhD Year 1

## 1. Technical Overview

Statistical Learning Theory bounds the **generalization gap** $|\text{err}_{\text{test}}(h) - \text{err}_{\text{train}}(h)|$ uniformly over a hypothesis class $\mathcal{H}$:

- **VC-Dimension PAC Bound:** Distribution-free combinatorial bound scaling with the Vapnik-Chervonenkis dimension $d_{\text{VC}} = d + 1$ for halfspaces in $\mathbb{R}^d$:
  $$\epsilon_{\text{VC}}(m, d, \delta) = \sqrt{\frac{8(d+1)\ln\!\left(\frac{2em}{d+1}\right) + 8\ln(4/\delta)}{m}}$$
  Because it depends on $\sqrt{d/m}$, the VC bound grows vacuous in high dimensions.
- **Empirical Rademacher Complexity Bound:** Data-dependent measure of how well $\mathcal{H}$ correlates with random Rademacher signs $\sigma_i \in \{\pm 1\}$. For norm-bounded linear predictors $\|w\|_2 \le B$ on unit-sphere data $\|x_i\|_2 = 1$, the supremum evaluates in closed form:
  $$\hat{\mathfrak{R}}_S(\mathcal{H}) = \frac{B}{m}\,\mathbb{E}_\sigma\!\left[\left\|\sum_{i=1}^m \sigma_i x_i\right\|_2\right], \qquad \epsilon_{\text{Rad}} = 2\hat{\mathfrak{R}}_S(\mathcal{H}) + 3\sqrt{\frac{\ln(2/\delta)}{2m}}$$
  This bound is **dimension-independent** ($O(1/\sqrt{m})$ regardless of $d$) and, at $d = 8$, **3–4x smaller** than the VC bound. The two bounds cover different losses: $\epsilon_{\text{Rad}}$ holds for the 1-Lipschitz ramp loss $\min(1, \max(0, 1 - y\langle w, x\rangle))$, which is never below the 0-1 loss, and not for the gap of the 0-1 error itself. The VC bound covers the 0-1 gap.

```mermaid
flowchart LR
    Data["Sample S = {(x_i, y_i)} on Unit Sphere S^{d-1}"] --> ERM["Averaged Perceptron ERM"]
    Data --> VC["VC Bound: O(sqrt(d log m / m))"]
    Data --> Rad["Empirical Rademacher: O(B*R / sqrt(m))"]
    ERM --> Gap["0-1 Error Gap"]
    ERM --> Ramp["Ramp-Loss Gap"]
    Gap -->|"<= VC"| VC
    Ramp -->|"<= Rad"| Rad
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

| Sample Size `m` | 0-1 Error Gap | VC-Dimension Bound (0-1) | Ramp-Loss Gap | Rademacher Bound (Ramp) |
| :--- | ---: | ---: | ---: | ---: |
| `m = 100` | 0.0135 | 1.8175 | 0.0151 | **0.5953** |
| `m = 250` | 0.0200 | 1.2591 | 0.0088 | **0.3788** |
| `m = 500` | 0.0065 | 0.9447 | 0.0042 | **0.2634** |
| `m = 1,000` | 0.0080 | 0.7044 | 0.0015 | **0.1876** |
| `m = 2,000` | 0.0020 | 0.5225 | 0.0145 | **0.1326** |

### 3.2 Dimension Dependence at `m = 500` (`||x||_2 = 1`, `||w||_2 = 1`)

| Ambient Dimension `d` | Rademacher Bound `O(1)` | VC-Dimension Bound `O(sqrt(d))` |
| :--- | ---: | ---: |
| `d = 2` | **0.261** | 0.630 |
| `d = 8` | **0.269** | 0.945 |
| `d = 16` | **0.268** | 1.204 |
| `d = 32` | **0.270** | 1.549 |

### 3.3 Why the Rademacher Bound Is Not a 0-1 Error Bound (`m = 200`, `d = 400`, Random Labels)

With more dimensions than samples, a halfspace fits random labels perfectly and then guesses on new data:

| Quantity | Value |
| :--- | ---: |
| 0-1 error gap | **0.4980** |
| Rademacher bound | 0.4292 |
| Ramp-loss gap | 0.0371 |
| VC bound | 4.0218 |

The 0-1 gap is above the Rademacher bound, while the ramp-loss gap stays far below it. The VC bound still holds for the 0-1 gap, but it is above 1 and so says nothing.

![PAC VC vs Rademacher Sample Scaling](charts/pac_vc_vs_rademacher_m.svg)

![VC vs Rademacher Dimension Dependence](charts/vc_vs_rademacher_dim.svg)
