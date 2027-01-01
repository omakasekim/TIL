# Differential Privacy: Laplace Mechanism & Rényi Differential Privacy (RDP) Accountant

> **Level:** PhD Year 1

## 1. Technical Overview

Differential Privacy (DP) provides a rigorous worst-case bound on how much a query output can reveal about any single individual's record in a dataset:

- **Laplace Mechanism ($\epsilon$-DP):** Adds zero-mean $\text{Laplace}(0, \Delta f / \epsilon)$ noise to a numeric query of $\ell_1$-sensitivity $\Delta f$, yielding exact theoretical root mean squared error $\text{RMSE} = \sqrt{2}\,\Delta f / \epsilon$.
- **Rényi Differential Privacy (RDP) Moment Accountant:** Tracking adaptive compositions of $k$ Gaussian mechanisms ($\sigma$-scaled noise) via naive Basic Composition ($O(k)$) or Dwork-Rothblum-Vadhan Advanced Composition ($O(\sqrt{k \ln(1/\delta)})$) severely overestimates privacy loss. Under RDP of order $\alpha > 1$, the Gaussian mechanism satisfies $(\alpha, \alpha / (2\sigma^2))$-RDP, which composes additively across $k$ queries and converts tightly to $(\epsilon, \delta)$-DP via $\epsilon(\delta) = \min_{\alpha > 1} \left(k \cdot \frac{\alpha}{2\sigma^2} + \frac{\ln(1/\delta)}{\alpha - 1}\right)$.

```mermaid
flowchart LR
    Q["k Adaptive Gaussian Queries (sigma=20.0)"] --> Basic["Basic Composition: O(k)"]
    Q --> Adv["Advanced Composition (DRV10): O(sqrt(k))"]
    Q --> RDP["RDP Accountant: sum alpha/(2*sigma^2)"]
    RDP --> Opt["Minimize k*alpha/(2*sigma^2) + ln(1/delta)/(alpha-1) over alpha > 1"]
    Opt --> Tight["Tightest (epsilon, delta)-DP Bound"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/differential-privacy-laplace-rdp/poc.py
python3 -W error -m unittest discover -s Reports/differential-privacy-laplace-rdp -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Composition Bound Tightness ($\sigma = 20.0, \delta = 10^{-5}$)

| Queries `k` | Basic Composition `ε` | Advanced (DRV10) `ε` | RDP Accountant `ε` |
| :--- | ---: | ---: | ---: |
| `k = 10` | 2.71 | 5.09 | **0.77** |
| `k = 50` | 14.29 | 14.72 | **1.76** |
| `k = 100` | 29.18 | 24.31 | **2.52** |
| `k = 250` | 74.90 | 49.57 | **4.11** |
| `k = 500` | 152.66 | 88.24 | **5.99** |

At `k = 500`, the RDP accountant tightens the cumulative privacy loss bound by **14.7x** over Advanced Composition and **25.5x** over Basic Composition.

### 3.2 Laplace Mechanism Privacy-Utility Tradeoff ($\Delta f = 1$, 2,000 trials)

| Privacy Budget `ε` | Empirical RMSE | Theoretical $\sqrt{2}/\epsilon$ |
| :--- | ---: | ---: |
| `ε = 0.2` | 6.988 | 7.071 |
| `ε = 0.5` | 2.700 | 2.828 |
| `ε = 1.0` | 1.403 | 1.414 |
| `ε = 2.0` | 0.717 | 0.707 |
| `ε = 4.0` | 0.366 | 0.354 |

![DP Composition Tightness](charts/dp_composition_tightness.svg)

![Laplace Privacy-Utility Tradeoff](charts/laplace_utility_tradeoff.svg)
