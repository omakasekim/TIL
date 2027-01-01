# Multilinear Sumcheck Protocol (Interactive & Fiat-Shamir)

> **Level:** PhD Year 2

## 1. Technical Overview

The **Sumcheck Protocol** (Lund-Fortnow-Karloff-Nisan) is the foundational interactive proof behind GKR, HyperPlonk, Spartan, and Jolt. Given a $v$-variate polynomial $G(x_1, \dots, x_v) = \prod_{j=1}^d P_j(x)$ formed as the product of $d$ multilinear extensions (MLEs) over $\mathbb{F}_p$ ($p = 2^{31} - 1$), the prover proves $H = \sum_{x \in \{0,1\}^v} G(x)$:

- **Linear-Time Bookkeeping Prover:** Maintains evaluation tables over $\{0,1\}^{v-i+1}$. In round $i$, evaluates the degree-$d$ univariate round polynomial $g_i(X) = \sum_{b \in \{0,1\}^{v-i}} G(r_1, \dots, r_{i-1}, X, b)$ at $X \in \{0, \dots, d\}$, interpolates its coefficients via Lagrange interpolation, and folds each table by binding $x_i \leftarrow r_i$. Evaluating $d$ tables at $d + 1$ points takes $O(d^2 \cdot 2^{v-i})$ time (total $O(d^2 \cdot 2^v)$, linear in the hypercube size).
- **Logarithmic Verifier & Soundness:** Across $v$ rounds, the verifier checks $\deg(g_i) \le d$ and $g_i(0) + g_i(1) = C_{i-1}$, samples $r_i$ via Fiat-Shamir from a transcript that starts with the polynomials and the claimed sum, sets $C_i = g_i(r_i)$, and ends with a single oracle evaluation $C_v \stackrel{?}{=} \prod_{j=1}^d P_j(r_1, \dots, r_v)$. By Schwartz-Zippel, soundness error is at most $\frac{v \cdot d}{p}$.

```mermaid
flowchart LR
    Claim["Claimed Sum H = sum_{x in {0,1}^v} prod_j P_j(x)"] --> R1["Round i=1..v: Prover sends degree-d poly g_i(X)"]
    R1 --> VCheck["Verifier checks g_i(0) + g_i(1) == C_{i-1}"]
    VCheck --> FS["Fiat-Shamir challenge r_i; C_i = g_i(r_i)"]
    FS --> Fold["Prover folds MLE tables at x_i = r_i (size halves)"]
    Fold -->|"i < v"| R1
    FS -->|"i == v"| Oracle["Final Oracle Check: C_v == prod_j P_j(r_1..r_v)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-sumcheck-protocol-multilinear/poc.py
python3 -W error -m unittest discover -s Reports/zk-sumcheck-protocol-multilinear -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Hypercube Scaling (Product Degree $d = 2$)

| Variables ($v$) | Hypercube Size ($2^v$) | Prover Field Ops | Verifier Round Ops | Proof Elements | Prover Time (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 4 | 16 | 210 | 38 | 12 | 0.097 |
| 6 | 64 | 882 | 56 | 18 | 0.181 |
| 8 | 256 | 3570 | 74 | 24 | 0.513 |
| 10 | 1024 | 14322 | 92 | 30 | 1.873 |
| 12 | 4096 | 57330 | 110 | 36 | 7.283 |

### 3.2 Degree Sensitivity ($v = 8$ Variables, $2^8 = 256$ Points)

| Product Degree ($d$) | Prover Field Ops | Verifier Ops | Proof Elements ($(d+1)\cdot v$) |
| :--- | ---: | ---: | ---: |
| 1 | 1275 | 49 | 16 |
| 2 | 3570 | 74 | 24 |
| 3 | 6885 | 99 | 32 |
| 4 | 11220 | 124 | 40 |

![Sumcheck Prover vs Verifier](charts/sumcheck_prover_vs_verifier.svg)

![Sumcheck Proof Size by Degree](charts/sumcheck_proof_size_by_degree.svg)
