# WHIR: Reed-Solomon Proximity Testing with Sumcheck Folding

> **Level:** PhD Year 4

## 1. Technical Overview

WHIR is a proof of proximity for constrained Reed-Solomon codes. It has a smaller proof and a faster verifier than classical FRI, because the code rate falls from round to round:

- **Constrained Reed-Solomon Folding:** Over a smooth multiplicative domain $D_0 \subset \mathbb{F}_{65537}^*$ ($p - 1 = 2^{16}$), each round commits to a codeword via a SHA-256 Merkle tree and folds cosets of $2^k$ values with $k$ random challenges, one halving $\frac{f(x)+f(-x)}{2} + \alpha \frac{f(x)-f(-x)}{2x}$ at a time. The degree bound falls by $2^k$, but the domain only halves, so the rate falls by $2^{k-1}$.
- **One Linear Constraint Instead of Separate Checks:** The folded polynomial must match the next oracle at one out-of-domain (OOD) point and at all queried points. These claims are merged into a single weighted sum over $\{0,1\}^m$, which the next round proves with $k$ sumcheck steps.
- **Where the Saving Comes From:** Under the Johnson bound a round at rate $\rho$ needs $\lambda / \log_2(1/\sqrt{\rho})$ queries. The first oracle has the same rate in both protocols and costs the same number of queries; WHIR saves on the later ones.
- **Non-Interactive Verification:** The verifier derives every challenge and query position itself from the commitments (Fiat-Shamir).

```mermaid
flowchart LR
    A["Oracle f_i on D_i, Claim sum f*W = s"] --> B["k Sumcheck Steps -> alpha_1..alpha_k"]
    B --> C["Commit Folded f_(i+1) on D_i^2 (half the size)"]
    C --> D["OOD Point + Open Random Cosets of 2^k"]
    D --> E["Merge Values into New Claim"]
    E --> F{"Degree small?"}
    F -- "No" --> A
    F -- "Yes" --> G["Check Final Polynomial and Claim Directly"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-whir-reed-solomon-proximity/poc.py
python3 -W error -m unittest discover -s Reports/zk-whir-reed-solomon-proximity -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Proof of Concept (Degree $< 64$, $k = 2$, 16-Bit Security Target)

The field has 16 bits, so this shows the protocol and not a secure instance. Repeated query positions are opened once:

| Code Rate (`rho`) | Domain `N` | Opened Cosets per Round | Proof (Bytes) | Prove (ms) | Verify (ms) | Corrupt Rejected |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| `1/2` | 128 | 18 / 12 / 6 | 5,748 | 1.30 | 0.50 | Yes |
| `1/4` | 256 | 14 / 7 / 7 | 5,332 | 1.78 | 0.37 | Yes |
| `1/8` | 512 | 9 / 8 / 7 | 5,236 | 3.21 | 0.40 | Yes |

For rate `1/8` the domain halves (`512 -> 256 -> 128`) while the degree bound falls by 4 (`64 -> 16 -> 4`). A first table that differs from the codeword in 25% of its positions is rejected.

### 3.2 Model for 100 Bits and an Initial Domain of $2^{20}$

Computed, not measured: Johnson bound for both protocols, 16 values folded per query, 16-byte field elements, 32-byte hashes, all Merkle paths counted in full:

| Code Rate (`rho`) | WHIR Queries per Round | FRI Queries per Round | WHIR Openings (KB) | FRI Openings (KB) | FRI / WHIR |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `1/2` | 200 / 50 / 29 / 20 | 4 x 200 | **219.0** | 450.0 | **2.05x** |
| `1/4` | 100 / 40 / 25 / 19 | 4 x 100 | **133.4** | 225.0 | **1.69x** |
| `1/8` | 67 / 34 / 23 / 17 | 4 x 67 | **101.7** | 150.8 | **1.48x** |

The gain is largest for a high starting rate, where the first round leaves the most room for the rate to fall.

![WHIR vs FRI Queries](charts/whir_vs_fri_queries.svg)

![WHIR Folding Rounds](charts/whir_folding_rounds.svg)
