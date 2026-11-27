# CKKS FHE Bootstrapping: CoeffsToSlots, ModRaise & Chebyshev Sine Eval

> **Level:** PhD Year 5

## 1. Technical Overview

CKKS supports approximate SIMD arithmetic on encrypted complex vectors, but every homomorphic multiplication consumes a modulus level. **CKKS Bootstrapping** refreshes a ciphertext back to a high modulus $Q \gg q$ so arbitrary-depth circuits can run:

- **SlotsToCoeffs & ModRaise:** Moves packed slot values into polynomial coefficients via inverse canonical embedding (unitary DFT over odd roots of unity) and lifts the ciphertext modulus from $q$ to $Q$, introducing an unknown integer wrap-around $t = m + q \cdot I$.
- **Homomorphic Modular Reduction (`EvalMod`):** Removes the integer wrap-around $I$ by homomorphically evaluating the periodic sine approximation $\frac{1}{2\pi}\sin(2\pi t) \approx m$ for small $|m|$.
- **Chebyshev + Paterson-Stockmeyer + Double-Angle:** Approximates $\sin(2\pi t / 2^r)$ and $\cos(2\pi t / 2^r)$ on $[-K, K]$ via Chebyshev polynomials, evaluates them in $O(\log \text{deg})$ multiplicative depth using Paterson-Stockmeyer, and applies $r$ double-angle iterations ($\sin 2\theta = 2\sin\theta\cos\theta$, $\cos 2\theta = 2\cos^2\theta - 1$) to achieve >31 bits of precision with minimal depth.

```mermaid
flowchart LR
    S["Packed Ciphertext Slots"] --> S2C["SlotsToCoeffs (Inv Canonical DFT)"]
    S2C --> MR["ModRaise: t = m + q*I"]
    MR --> CH["Chebyshev Eval of sin/cos(2*pi*t / 2^r)"]
    CH --> DA["r Double-Angle Squarings"]
    DA --> C2S["CoeffsToSlots -> Refreshed Slots"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-fhe-ckks-bootstrapping-sine-eval/poc.py
python3 -W error -m unittest discover -s Reports/pqc-fhe-ckks-bootstrapping-sine-eval -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Bootstrapping Precision & Multiplicative Depth (8 Complex Slots, $|I| \le 3$)

| EvalMod Configuration | Chebyshev Degree | Double-Angle ($r$) | Max Slot Error | Precision (Bits) | Mult Depth | Time (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `deg=11, r=0` | 11 | 0 | `0.129420735` | 2.95 | 5 | `0.288` |
| `deg=15, r=1` | 15 | 1 | `0.028264508` | 5.14 | 6 | `0.331` |
| `deg=15, r=2` | 15 | 2 | `0.000007986` | 16.93 | 7 | `0.333` |
| `deg=21, r=2` | 21 | 2 | `< 1e-9` | **31.12** | 8 | `0.538` |
| `deg=21, r=3` | 21 | 3 | `< 1e-9` | **31.25** | 9 | `0.527` |

![CKKS Bootstrap Precision](charts/ckks_bootstrap_precision.svg)

![CKKS Depth vs Precision](charts/ckks_depth_vs_precision.svg)
