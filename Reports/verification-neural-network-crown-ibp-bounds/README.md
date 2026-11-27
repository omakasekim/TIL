# Neural Network Verification: CROWN, IBP & Linear Relaxation Bounds

> **Level:** PhD Year 5

## 1. Technical Overview

Formal verification of neural network robustness certifies that for every perturbed input $x' \in \mathcal{B}_\infty(x, \epsilon)$, the network's output logit margin $f_{y}(x') - f_{c}(x') > 0$ holds for all competing classes $c \ne y$. Pure **Interval Bound Propagation (IBP)** is fast ($O(L)$ matrix-vector products) but suffers from the dependency problem, causing box bounds to explode exponentially with depth. **CROWN** tightens these intervals via backward linear relaxation across ReLU activations:

- **Interval Bound Propagation (IBP):** Propagates axis-aligned hyperboxes $[l^{(k)}, u^{(k)}]$ layer by layer using positive/negative weight splits $W^+ l + W^- u + b$, ignoring inter-neuron correlations.
- **CROWN Backward Linear Relaxation:** For unstable ReLU neurons ($l < 0 < u$), replaces $\text{ReLU}(z)$ with a linear upper chord $\frac{u}{u - l}(z - l)$ and an adaptive lower slope $\alpha \in \{0, 1\}$ (chosen by minimum triangle area: $\alpha = 1$ if $u > -l$, else $0$), back-substituting all linear inequalities directly to the input $\ell_\infty$ ball.
- **CROWN-IBP Hybrid:** Uses cheap IBP pre-activation bounds to parameterize the ReLU relaxations while running CROWN backward substitution at the output layer, trading a modest tightness gap for faster training-time certification.

```mermaid
flowchart LR
    IN["Input Ball B_inf(x, eps)"] --> IBP["Forward IBP Box Bounds"]
    IBP --> RELU["Unstable ReLU Detection (l < 0 < u)"]
    RELU --> LIN["Linear Relaxation (Upper Chord + Adaptive Alpha)"]
    LIN --> BACK["CROWN Backward Substitution to Input Layer"]
    BACK --> CERT["Sound Margin Lower Bound > 0 => Certified"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-neural-network-crown-ibp-bounds/poc.py
python3 -W error -m unittest discover -s Reports/verification-neural-network-crown-ibp-bounds -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Certified Robustness & Output Bound Width Across $\ell_\infty$ Perturbation Radii ($N = 24$ samples)

| $\ell_\infty$ Radius ($\epsilon$) | IBP Certified (%) | CROWN-IBP Certified (%) | CROWN Certified (%) | IBP Avg Width | CROWN-IBP Avg Width | CROWN Avg Width | Batch Time (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `0.02` | `70.8%` | `100.0%` | `100.0%` | `0.198` | `0.051` | `0.048` | `13.79` |
| `0.05` | `12.5%` | `87.5%` | `100.0%` | `0.487` | `0.148` | `0.127` | `13.66` |
| `0.10` | `0.0%` | `25.0%` | `41.7%` | `0.976` | `0.367` | `0.277` | `13.71` |
| `0.15` | `0.0%` | `0.0%` | `8.3%` | `1.439` | `0.650` | `0.460` | `13.60` |
| `0.20` | `0.0%` | `0.0%` | `0.0%` | `1.892` | `0.963` | `0.677` | `13.69` |

- **Tightness Advantage:** At $\epsilon = 0.05$, CROWN certifies `100.0%` of inputs and CROWN-IBP certifies `87.5%`, compared to only `12.5%` for IBP, while shrinking average output interval width by `3.83x` (`0.487` down to `0.127`).
- **Soundness Guarantee:** Monte Carlo adversarial sampling over $\mathcal{B}_\infty(x, \epsilon)$ confirms all concrete outputs lie strictly within the computed IBP, CROWN-IBP, and CROWN intervals.

![Certified Robustness vs Epsilon](charts/certified_robustness.svg)

![Output Bound Width Tightness](charts/bound_width_tightness.svg)
