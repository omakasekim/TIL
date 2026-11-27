# Fault-Tolerant Quantum Computing: Bravyi-Kitaev 15-to-1 Magic State Distillation

> **Level:** PhD Year 4

## 1. Technical Overview

By the Eastin-Knill theorem, no quantum error-correcting code can implement a universal gate set transversally. Fault-tolerant architectures (such as surface codes) therefore execute Clifford gates transversally and inject non-Clifford $T$-gates via **Magic State Distillation**:

- **Punctured $[[15, 1, 3]]$ Quantum Reed-Muller Code:** Constructs the exact $4 \times 15$ binary $X$-stabilizer parity-check matrix $H_X$ (columns = 4-bit binary expansions of $1 \dots 15$). Because the code has distance $d = 3$, every single-qubit and two-qubit $Z$-error produces a non-zero syndrome $s = H_X e \bmod 2$ and is rejected by post-selection.
- **Cubic Error Suppression ($p_{\text{out}} \approx 35 p^3$):** Only weight-$\ge 3$ odd-parity codewords pass with trivial syndrome $s = 0$ and cause a logical error $e_L = (\sum_i e_i) \bmod 2$. Both exact weight-enumerator analysis and 25,000-trial Monte Carlo syndrome simulation confirm cubic suppression below the $\approx 14.1\%$ distillation threshold.
- **Concatenated Multi-Round $T$-Factories:** Recursive concatenation across 1, 2, and 3 distillation rounds drives physical error rates down to algorithm-scale logical fidelity ($< 10^{-33}$) while quantifying exact expected raw $T$-state overhead ($15^k / \prod P_{\text{accept}}$).

```mermaid
flowchart LR
    A["15 Noisy Physical |T> States (Error p)"] --> B["[[15, 1, 3]] Reed-Muller Syndrome s = H_X * e mod 2"]
    B --> C{"Trivial Syndrome s == 0?"}
    C -- "No (Reject)" --> D["Discard & Retry"]
    C -- "Yes (Post-Select)" --> E["1 Distilled Logical |T> State (Error ~ 35 p^3)"]
    E --> F["Feed into Next Concatenated Round"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/quantum-fault-tolerant-magic-state-distillation/poc.py
python3 -W error -m unittest discover -s Reports/quantum-fault-tolerant-magic-state-distillation -v
```

---

## 3. Benchmark Results & Visual Analysis

### Single-Round Monte Carlo Verification (25,000 Trials per Error Rate)

| Physical Error $p_{\text{in}}$ | Acceptance Rate | Exact Analytical $p_{\text{out}}$ | Monte Carlo $p_{\text{out}}$ | Suppression Factor |
| :--- | ---: | ---: | ---: | ---: |
| `0.02` (2%) | 73.61% | `0.00030` | `0.00043` | **66.7x** |
| `0.04` (4%) | 54.54% | `0.00255` | `0.00191` | **15.7x** |
| `0.06` (6%) | 40.36% | `0.00918` | `0.00882` | **6.5x** |
| `0.08` (8%) | 29.58% | `0.02317` | `0.02366` | **3.5x** |
| `0.10` (10%) | 21.76% | `0.04773` | `0.05166` | **2.1x** |
| `0.12` (12%) | 16.70% | `0.08550` | `0.08238` | **1.4x** |

### Concatenated Multi-Round $T$-Factory ($p_{\text{phys}} = 0.01$)

| Distillation Level | Input Error $p_{\text{in}}$ | Output Error $p_{\text{out}}$ | $-\log_{10}(p_{\text{out}})$ | Round Accept % | Expected Raw $T$-States |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Round 1 | `1.000e-02` | `3.609e-05` | 4.44 | 86.01% | 17.4 |
| Round 2 | `3.609e-05` | `1.645e-12` | 11.78 | 99.95% | 261.7 |
| Round 3 | `1.645e-12` | `1.558e-34` | **33.81** | 100.00% | 3,926.1 |

Starting from 1% physical $T$-state noise, two concatenated rounds reach $1.65 \times 10^{-12}$ (sufficient for utility-scale quantum chemistry circuits) at 261.7 raw $T$-states per logical $T$, and three rounds reach $1.56 \times 10^{-34}$.

![Magic State Error Suppression](charts/magic_state_error_suppression.svg)

![Distillation Factory Overhead](charts/distillation_factory_overhead.svg)
