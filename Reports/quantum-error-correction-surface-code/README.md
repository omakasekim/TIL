# Quantum Error Correction: Planar Surface Code & MWPM Decoder

> **Level:** PhD Year 2

## 1. Technical Overview

The **Planar Surface Code** (Kitaev) is the leading topological quantum error-correcting code due to its 2D nearest-neighbor stabilizer layout and high physical error threshold (~10% under independent bit-flip noise):

- **Topological Lattice Geometry:** A distance-$d$ planar code uses $d^2 + (d - 1)^2$ data qubits (horizontal and vertical edges) and $d(d - 1)$ $Z$-stabilizer vertices. Any homologically trivial closed error loop commutes with logical $Z_L$, while a chain spanning the left and right rough $X$-boundaries causes a logical $X_L$ error.
- **Minimum-Weight Perfect Matching (MWPM) Decoder:** Pairs observed $Z$-stabilizer syndrome defects either to each other or to the nearest rough $X$-boundary to minimize total Manhattan correction weight (exact DP over defect subsets for $\le 12$ defects, exact DP over lattice columns above that). A distance-$d$ code deterministically corrects every error of weight $\le \lfloor (d - 1) / 2 \rfloor$.
- **Error-Correction Threshold:** Below $p_{\text{th}} \approx 0.10$, scaling $d = 3 \to 5 \to 7$ suppresses logical error rates (e.g., at $p = 0.04$: $p_L$ drops from `0.0300` to `0.0033`); above threshold ($p = 0.14$), larger lattices degrade $p_L$ (`0.2400` $\to$ `0.2817`).

```mermaid
flowchart LR
    Noise["Physical X-Error Channel (Rate p)"] --> Stab["Measure d*(d-1) Z-Stabilizers -> Syndrome Defects"]
    Stab --> MWPM["MWPM Decoder: Pair Defects or Match to Left/Right Boundary"]
    MWPM --> Corr["Apply Shortest-Path Correction Chain C"]
    Corr --> Check{"Residual (E xor C) Crosses Logical Z_L Odd Times?"}
    Check -->|"Even"| Ok["Logical State Preserved"]
    Check -->|"Odd"| Fail["Logical X_L Error"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/quantum-error-correction-surface-code/poc.py
python3 -W error -m unittest discover -s Reports/quantum-error-correction-surface-code -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Monte Carlo Logical Error Rate $p_L$ (600 Shots per Point)

| Physical Error Rate ($p$) | $d = 3$ (13 Qubits) | $d = 5$ (41 Qubits) | $d = 7$ (85 Qubits) | Regime |
| :--- | ---: | ---: | ---: | :--- |
| 0.02 | 0.0133 | 0.0000 | 0.0017 | Sub-threshold |
| 0.04 | 0.0300 | 0.0217 | 0.0033 | Sub-threshold |
| 0.06 | 0.0533 | 0.0383 | 0.0283 | Sub-threshold |
| 0.08 | 0.1300 | 0.1017 | 0.0783 | Sub-threshold |
| 0.10 | 0.1917 | 0.1467 | 0.1367 | Near-threshold |
| 0.14 | 0.2400 | 0.2833 | 0.2817 | Above-threshold |

With 600 shots, one logical error is `0.0017`, so the `d = 5` and `d = 7` entries at $p = 0.02$ (0 and 1 errors) are not distinguishable.

![Surface Code Threshold](charts/surface_code_threshold.svg)

![Surface Code Sub-Threshold Suppression](charts/surface_code_suppression.svg)
