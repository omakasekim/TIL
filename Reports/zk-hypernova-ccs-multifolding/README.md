# HyperNova: Customizable Constraint Systems (CCS) & Multi-Folding

> **Level:** PhD Year 3

## 1. Technical Overview

HyperNova generalizes Nova-style Incrementally Verifiable Computation (IVC) from quadratic R1CS to arbitrary higher-degree constraint systems without paying for cross-term commitments:

- **Customizable Constraint Systems (CCS):** Unifies R1CS, Plonkish, and AIR as a single multilinear equation $\sum_{i=0}^{q-1} c_i \prod_{j \in S_i} (M_j z) = \mathbf{0}$, allowing degree-$d$ custom gates directly without quadratic flattening blowup.
- **Linearized CCS (LCCS):** Represents the running folded accumulator as multilinear extension (MLE) evaluation claims $v_j = \widetilde{M_j z}(r_x)$ at a random point $r_x \in \mathbb{F}_p^s$.
- **Sumcheck Multi-Folding (NIMFS):** Folds 1 running LCCS instance and $\mu$ fresh CCS instances into a single LCCS instance via an $s$-round Fiat-Shamir sumcheck over $\mathbb{F}_p$, requiring **zero cross-term commitments** (unlike Nova's $O(\mu)$ or Sangria's $O(d-1)$ cross-term commitments). The verifier sees only instances and the proof: it binds them all into the challenges and folds the homomorphic witness commitments itself.

```mermaid
flowchart LR
    L0["Running LCCS (r_x, v_0..v_{t-1})"] --> SC["s-Round Fiat-Shamir Sumcheck (deg d+1)"]
    C1["mu Fresh CCS Instances"] --> SC
    SC --> EV["Evaluate MLEs at r_x' (sigma, theta)"]
    EV --> RL["Random Linear Combination (rho)"]
    RL --> L1["Single Folded LCCS (0 Cross-Term Commits)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-hypernova-ccs-multifolding/poc.py
python3 -W error -m unittest discover -s Reports/zk-hypernova-ccs-multifolding -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Multi-Folding Scaling by Batch Arity ($\mu$ CCS Instances Folded into 1 LCCS, $m = 16, d = 2$)

| Batch Arity ($\mu$) | Fold + Verify Time (ms) | Proof Field Elems | Verifier Field Ops (by formula) | HyperNova Cross-Commits | Nova Cross-Commits |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `mu = 1` | `0.574` | 22 | 39 | **0** | 1 |
| `mu = 2` | `0.738` | 25 | 43 | **0** | 2 |
| `mu = 4` | `0.998` | 31 | 51 | **0** | 4 |
| `mu = 8` | `1.692` | 43 | 67 | **0** | 8 |

### 3.2 Native High-Degree CCS vs. R1CS Quadratic Flattening (16 Custom Gates)

| Gate Degree $d$ | HyperNova CCS Rows | R1CS Flattened Rows | Proof Field Elems | HyperNova Cross-Commits | Sangria Cross-Commits |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `deg = 2` | **16** | 16 | 22 | **0** | 1 |
| `deg = 3` | **16** | 32 | 28 | **0** | 2 |
| `deg = 4` | **16** | 48 | 34 | **0** | 3 |
| `deg = 5` | **16** | 64 | 40 | **0** | 4 |

- **Soundness Check:** Tampering with a single witness coordinate causes the sumcheck verifier to reject at round 0 (`tampered_rejected = true`). The commitment group has a 31-bit order, so it shows the algebra and gives no real security.

![CCS vs R1CS Rows](charts/ccs_vs_r1cs_rows.svg)

![Multi-Folding Proof Size](charts/multifold_proof_size.svg)
