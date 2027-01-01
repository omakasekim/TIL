# Nova-Style IVC & Relaxed R1CS Folding Scheme

> **Level:** PhD Year 2

## 1. Technical Overview

**Nova** achieves Incrementally Verifiable Computation (IVC) without SNARK-inside-a-SNARK recursion by introducing a **folding scheme** for **Relaxed R1CS**:

- **Relaxed R1CS Relation:** Generalizes standard R1CS $(A Z) \circ (B Z) = C Z$ to $(A Z) \circ (B Z) = u \cdot (C Z) + E$, introducing a scalar relaxation factor $u \in \mathbb{F}_p$ and an error (slack) vector $E \in \mathbb{F}_p^m$. Fresh instances have $u = 1$ and $E = \vec{0}$.
- **Homomorphic Vector Commitments:** Witness $W$ and slack $E$ are committed using an additively homomorphic Pedersen commitment over the prime-order-$p$ subgroup of $\mathbb{Z}_q^*$ ($p = 10^9 + 7$, $q = 44000000309$), satisfying $\text{Comm}(v_1 + r v_2) = \text{Comm}(v_1) \cdot \text{Comm}(v_2)^r \bmod q$.
- **Cross-Term & Fiat-Shamir Folding:** Given two instances $(U_1, W_1)$ and $(U_2, W_2)$, the prover computes the cross-term $T = (A Z_1) \circ (B Z_2) + (A Z_2) \circ (B Z_1) - u_1 (C Z_2) - u_2 (C Z_1)$, commits to $T$, derives challenge $r = H(U_1, U_2, \text{Comm}(T))$, and folds $Z' = Z_1 + r Z_2$, $u' = u_1 + r u_2$, and $E' = E_1 + r T + r^2 E_2$. The verifier folds only the commitments and public I/O in $O(|X|)$ work. It also checks that each step is fresh and starts from the previous output; full Nova moves this check into the step circuit, which this module does not do.

```mermaid
flowchart LR
    S1["Running Relaxed R1CS (U_acc, W_acc)"] --> CT["Compute Cross-Term T & Comm(T)"]
    S2["Fresh Step Instance (u=1, E=0)"] --> CT
    CT --> FS["Fiat-Shamir Challenge r = H(U_acc, U_step, Comm_T)"]
    FS --> FoldW["Prover Folds Z' = Z1 + r*Z2, E' = E1 + r*T + r^2*E2"]
    FS --> FoldV["Verifier Folds Comm(W'), Comm(E'), u', X'"]
    FoldW --> Check["Final Single Relaxed R1CS Check (O(m) regardless of N)"]
    FoldV --> Check
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-ivc-folding-nova-relaxed-r1cs/poc.py
python3 -W error -m unittest discover -s Reports/zk-ivc-folding-nova-relaxed-r1cs -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 IVC Chain Length Scaling (4 Cubic Rounds / Step = 12 R1CS Constraints)

| IVC Steps ($N$) | Naive Unfolded Constraints | Nova Final Constraints | Avg Fold Latency (ms) | Total Chain Time (ms) | Satisfied |
| :--- | ---: | ---: | ---: | ---: | :---: |
| 4 | 48 | 12 | 0.062 | 0.321 | True |
| 8 | 96 | 12 | 0.052 | 0.607 | True |
| 16 | 192 | 12 | 0.054 | 1.305 | True |
| 32 | 384 | 12 | 0.051 | 2.563 | True |
| 64 | 768 | 12 | 0.056 | 5.629 | True |

### 3.2 Step-Circuit Size Sensitivity ($N = 16$ Steps)

| Cubic Rounds / Step | Constraints / Step | Avg Fold Latency (ms) | Total 16-Step Time (ms) |
| :--- | ---: | ---: | ---: |
| 2 | 6 | 0.037 | 0.821 |
| 4 | 12 | 0.053 | 1.305 |
| 8 | 24 | 0.093 | 2.469 |
| 16 | 48 | 0.157 | 4.595 |

![Nova IVC Work Scaling](charts/nova_ivc_work_scaling.svg)

![Nova Folding Breakdown](charts/nova_folding_breakdown.svg)
