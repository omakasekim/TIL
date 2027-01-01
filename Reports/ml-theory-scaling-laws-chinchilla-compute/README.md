# Neural Scaling Laws: Chinchilla Compute-Optimal Frontier & IsoFLOP Analysis

> **Level:** PhD Year 5

## 1. Technical Overview

The parametric **Chinchilla neural scaling law** models pre-training cross-entropy loss as a power-law sum of irreducible text entropy, finite-parameter error, and finite-data error:

$$L(N, D) = E + \frac{A}{N^\alpha} + \frac{B}{D^\beta}, \qquad C \approx 6 N D$$

with empirical constants $E = 1.69$, $A = 406.4$, $B = 410.7$, $\alpha = 0.34$, $\beta = 0.28$:

- **Closed-Form KKT Compute-Optimal Frontier:** Minimizing $L(N, D)$ subject to $6ND = C$ via Lagrange multipliers yields $N^*(C) = G (C / 6)^{\frac{\beta}{\alpha+\beta}}$ and $D^*(C) = G^{-1} (C / 6)^{\frac{\alpha}{\alpha+\beta}}$, scaling parameters and tokens nearly symmetrically ($\frac{\beta}{\alpha+\beta} \approx 0.452$, $\frac{\alpha}{\alpha+\beta} \approx 0.548$).
- **Numerical IsoFLOP Verification:** Golden-section search along each $6ND = C$ contour matches the analytical KKT optimum to `< 1.6e-7` relative error across 5 orders of magnitude ($10^{19}$ to $10^{23}$ FLOPs).
- **Training-Optimal vs. Inference-Optimal Over-Training:** Training a smaller model past the Chinchilla token ratio ($D / N = 100$) incurs a tiny validation loss penalty (`+0.0002` nats at $10^{23}$ FLOPs) while shrinking inference-time parameter count (`12.91B` vs `14.60B`), explaining modern over-trained deployment models.

```mermaid
flowchart LR
    BUDGET["Compute Budget C = 6 N D"] --> KKT["Analytical KKT Optimum (N*, D*)"]
    BUDGET --> ISO["Numerical Golden-Section IsoFLOP Search"]
    KKT --> VER["Verify Relative Error < 1e-6"]
    ISO --> VER
    VER --> CMP["Compare Regimes: Chinchilla vs. Kaplan (4x N*) vs. Over-Trained (D/N=100)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-theory-scaling-laws-chinchilla-compute/poc.py
python3 -W error -m unittest discover -s Reports/ml-theory-scaling-laws-chinchilla-compute -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Compute-Optimal Frontier & Regime Comparison ($C = 10^{19}$ to $10^{23}$ FLOPs)

| Compute Budget ($C$) | Chinchilla $N^*$ (B) | Chinchilla $D^*$ (B) | Optimal $D^*/N^*$ | Chinchilla Loss | Over-Trained ($D/N=100$) Loss | Kaplan ($4\times N^*$) Loss | KKT vs. Numerical Rel Err |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `1e19` | `0.228` | `7.31` | `32.1` | `2.9857` | `3.0060` | `3.1028` | `2.5e-08` |
| `1e20` | `0.645` | `25.85` | `40.1` | `2.5998` | `2.6090` | `2.6821` | `8.9e-08` |
| `1e21` | `1.824` | `91.36` | `50.1` | `2.3289` | `2.3325` | `2.3866` | `7.0e-08` |
| `1e22` | `5.160` | `322.97` | `62.6` | `2.1386` | `2.1398` | `2.1791` | `1.57e-07` |
| `1e23` | `14.598` | `1,141.68` | `78.2` | `2.0050` | `2.0052` | `2.0335` | `1.48e-07` |

- **Shape of the IsoFLOP Bowl:** At $10^{22}$ FLOPs the penalty is nearly symmetric in $\log N$: a model of $4 N^*$ loses `+0.0405` nats (`2.1791` vs `2.1386`) and one of $N^*/4$ loses `+0.0429`; $2 N^*$ and $N^*/2$ lose `+0.0102` and `+0.0104`.
- **Why Over-Training Is Cheap Here:** $D/N = 100$ costs only `+0.0012` nats (`2.1398`) because it is a small step from the optimum, $0.79 N^*$, where the bowl is flat. It still cuts serving size by `20.9%` (`4.082B` vs `5.160B`).

![IsoFLOP Loss Contours](charts/chinchilla_isoflop_curves.svg)

![Scaling Regime Loss Comparison](charts/chinchilla_vs_overtrained_loss.svg)
