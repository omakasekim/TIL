# Quantum LDPC Bivariate Bicycle (BB) CSS Codes over $\mathbb{F}_2$

> **Level:** PhD Year 5

## 1. Technical Overview

Planar **Surface Codes** achieve high fault-tolerance thresholds but suffer from a vanishing encoding rate $k / n \to 0$, requiring thousands of physical qubits to encode a dozen logical qubits at distance $d = 12$. **Bivariate Bicycle (BB) Quantum LDPC Codes** achieve an order-of-magnitude reduction in physical qubit overhead using sparse weight-6 checks over commuting cyclic matrices:

- **Algebraic Construction over $\mathbb{F}_2$:** Define commuting shift operators $x = S_\ell \otimes I_m$ and $y = I_\ell \otimes S_m$ of dimension $\ell m \times \ell m$, and weight-3 polynomials $A = x^{a_1} + y^{a_2} + y^{a_3}$, $B = y^{b_1} + x^{b_2} + x^{b_3}$. The CSS parity-check matrices $H_X = [A \mid B]$ and $H_Z = [B^T \mid A^T]$ automatically satisfy $H_X H_Z^T = A B + B A = 0 \pmod 2$.
- **Exact Logical Dimension via $\mathbb{F}_2$ Rank:** Bit-packed Gaussian elimination computes the exact logical qubit count $k = n - \text{rank}(H_X) - \text{rank}(H_Z)$, recovering canonical codes including the **`[[144, 12, 12]]` Gross Code** (`288` total physical qubits vs. `3,444` for an equivalent rotated surface code — an `11.96x` reduction).
- **Iterative Syndrome Decoding:** Sparse Tanner-graph check weights (degree 6) enable fast iterative bit-flip decoding that suppresses logical frame error rates far below unencoded physical error rates.

```mermaid
flowchart LR
    POLY["Polynomials A(x,y), B(x,y) over GF(2) (Weight 3 Each)"] --> CSS["CSS Matrices H_X = [A|B], H_Z = [B^T|A^T] (Weight 6)"]
    CSS --> ORTH["Verify H_X H_Z^T = 0 mod 2"]
    ORTH --> RANK["GF(2) Gaussian Elimination -> Exact k = n - rank(H_X) - rank(H_Z)"]
    RANK --> DEC["Iterative Syndrome Bit-Flip Decoder"]
    DEC --> LOG["11.96x Qubit Savings vs. Rotated Surface Code (Gross [[144,12,12]])"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/quantum-qldpc-bivariate-bicycle-codes/poc.py
python3 -W error -m unittest discover -s Reports/quantum-qldpc-bivariate-bicycle-codes -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Exact $\mathbb{F}_2$ Dimensions & Qubit Overhead vs. Rotated Surface Code

| Code Name | Parameters $[[n, k, d]]$ | Encoding Rate ($k/n$) | CSS Valid | BB Total Qubits (Data+Ancilla) | Surface Code Total Qubits | Qubit Savings |
| :--- | :--- | ---: | :--- | ---: | ---: | ---: |
| `BB-72` | `[[72, 12, 6]]` | `0.1667` | `True` | `144` | `852` | `5.92x` |
| `BB-90` | `[[90, 8, 10]]` | `0.0889` | `True` | `180` | `1,592` | `8.84x` |
| `BB-108` | `[[108, 8, 10]]` | `0.0741` | `True` | `216` | `1,592` | `7.37x` |
| `BB-144 (Gross)` | `[[144, 12, 12]]` | `0.0833` | `True` | `288` | `3,444` | `11.96x` |

### 3.2 Iterative Syndrome Decoding Frame Error Rate (300 Monte Carlo Trials / Point)

| Physical Error Rate ($p$) | Unencoded 12-Qubit Frame Error | BB `[[72, 12, 6]]` FER | Gross `[[144, 12, 12]]` FER |
| :--- | ---: | ---: | ---: |
| `0.002` | `0.0237` | `0.0000` | `0.0000` |
| `0.005` | `0.0584` | `0.0000` | `0.0000` |
| `0.010` | `0.1136` | `0.0100` | `0.0100` |
| `0.015` | `0.1659` | `0.0167` | `0.0200` |
| `0.020` | `0.2153` | `0.0467` | `0.0467` |

- **Error Suppression & Overhead Breakthrough:** At $p = 0.002$ and $p = 0.005$, both `BB-72` and the `Gross [[144, 12, 12]]` code show no frame errors in 300 trials (vs up to `5.84%` unencoded), while the Gross code encodes `12` distance-12 logical qubits using `11.96x` fewer physical qubits than rotated surface codes.

![Bivariate Bicycle vs Surface Code Overhead](charts/bb_vs_surface_overhead.svg)

![Bivariate Bicycle Logical Error Rate](charts/bb_logical_error_rate.svg)
