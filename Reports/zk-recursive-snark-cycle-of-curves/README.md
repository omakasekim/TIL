# Recursive SNARKs & Cycle of Elliptic Curves (Pasta-Style 2-Cycle)

> **Level:** PhD Year 3

## 1. Technical Overview

Incrementally Verifiable Computation (IVC) requires verifying a previous SNARK proof inside an arithmetic circuit. On a single elliptic curve $E(\mathbb{F}_p)$ of order $q \ne p$, group operations use coordinates in $\mathbb{F}_p$ while the circuit computes natively over the scalar field $\mathbb{F}_q$, forcing expensive non-native limb arithmetic:

- **Pasta-Style 2-Cycle:** Constructs two prime-order curves $E_1 / \mathbb{F}_p$ and $E_2 / \mathbb{F}_q$ such that $|E_1(\mathbb{F}_p)| = q$ and $|E_2(\mathbb{F}_q)| = p$. Verification of $E_1$ commitments executes natively in $E_2$'s circuit (scalar field $\mathbb{F}_p$), and vice versa.
- **Alternating Accumulation (IVC):** Each recursion step folds the new step commitment into a running accumulator on $E_1$ and defers the elliptic-curve check to $E_2$, yielding $O(1)$ final decider verification independent of recursion depth. This module runs the accumulation on real curves, but it does not build the verifier circuits: the decider shows that both accumulated commitments open, not that every state followed from the previous one.
- **Non-Native Avoidance:** Eliminates $O(L^2)$ multi-limb multiplication, modular quotient reduction, and range checks per field operation inside the recursive verifier circuit.

```mermaid
flowchart LR
    E1["Curve E1 / F_p (order q)"] -- "coords in F_p -> native to E2 circuit" --> E2["Curve E2 / F_q (order p)"]
    E2 -- "coords in F_q -> native to E1 circuit" --> E1
    E1 --> DEC["O(1) Final Decider (2 MSM checks)"]
    E2 --> DEC
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-recursive-snark-cycle-of-curves/poc.py
python3 -W error -m unittest discover -s Reports/zk-recursive-snark-cycle-of-curves -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Discovered Prime-Order 2-Cycle (`2.533 ms`)

- **MiniPallas ($E_1$):** $y^2 = x^3 + 3$ over $\mathbb{F}_{199}$ with exact prime order $q = 211$.
- **MiniVesta ($E_2$):** $y^2 = x^3 + 2$ over $\mathbb{F}_{211}$ with exact prime order $p = 199$.

### 3.2 Estimated Recursive Verifier R1CS Constraints per EC Scalar Multiplication (64-bit Limbs)

Counts from a cost formula (6 field multiplications per scalar bit; $2L^2 + 12L$ constraints per non-native multiplication), not from a compiled circuit:

| Scalar Bit-Width | Limbs ($L$) | Native Cycle Constraints | Non-Native Single-Curve Constraints | Non-Native Overhead |
| :--- | ---: | ---: | ---: | ---: |
| `128-bit` | 2 | **1,024** | 25,088 | `24.5x` |
| `192-bit` | 3 | **1,536** | 63,360 | `41.2x` |
| `256-bit` | 4 | **2,048** | 124,928 | **`61.0x`** |
| `384-bit` | 6 | **3,072** | 336,384 | `109.5x` |

### 3.3 Alternating IVC Depth Scaling (Constant $O(1)$ Decider = 2 MSM Checks)

| IVC Depth (Steps) | Prover Time (ms) | Decider MSM Points | Accumulators Open |
| :--- | ---: | ---: | :--- |
| `4` | `0.116` | 2 | `True` |
| `8` | `0.164` | 2 | `True` |
| `16` | `0.304` | 2 | `True` |
| `32` | `0.571` | 2 | `True` |
| `64` | `1.116` | 2 | `True` |

![Cycle vs Non-Native Constraints](charts/cycle_vs_non_native_constraints.svg)

![IVC Depth Scaling](charts/ivc_depth_scaling.svg)
