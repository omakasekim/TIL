# WHIR: Reed-Solomon Proximity Testing with Sumcheck Folding

> **Level:** PhD Year 4

## 1. Technical Overview

WHIR (Wide-Hash IOP of Proximity for Reed-Solomon codes) accelerates hash-based polynomial commitment verification compared to classical FRI by combining multi-round sumcheck constraints with aggressive rate-shifting folds:

- **Constrained Reed-Solomon Folding:** Over a smooth multiplicative domain $D_0 \subset \mathbb{F}_{65537}^*$ ($p - 1 = 2^{16}$), each folding round commits to the codeword via a SHA-256 Merkle tree, folds paired evaluations $(f(x), f(-x))$ into $f'(x^2) = \frac{f(x)+f(-x)}{2} + \alpha \frac{f(x)-f(-x)}{2x}$, and binds an out-of-domain (OOD) evaluation $f'(z)$ to enforce list-decoding uniqueness.
- **Query Complexity Reduction:** By shifting the code rate more rapidly across folding rounds, WHIR achieves $\lambda = 100$-bit conjectured soundness with roughly **2x fewer queries** on the largest initial domain than classical FRI, cutting Merkle authentication path bytes in half.
- **Soundness Verification:** Any codeword corrupted on 25% of domain positions fails Merkle + folding consistency checks or final low-degree polynomial verification.

```mermaid
flowchart LR
    A["RS Codeword f^(0) on D_0"] --> B["Merkle Commit + OOD Sample z"]
    B --> C["Random Fold Challenge alpha"]
    C --> D["Spot-Check Paired Cosets (x, -x)"]
    D --> E{"deg <= 2?"}
    E -- "No" --> B
    E -- "Yes" --> F["Direct Low-Degree + OOD Verification"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-whir-reed-solomon-proximity/poc.py
python3 -W error -m unittest discover -s Reports/zk-whir-reed-solomon-proximity -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured over $\mathbb{F}_{65537}$ for degree $d = 16$ across blowup rates $\rho \in \{1/2, 1/4, 1/8\}$, with projected 100-bit soundness query counts and $N = 2^{20}$ Merkle proof sizes:

| Code Rate (`rho`) | PoC Domain `N` | WHIR Queries (100b) | FRI Queries (100b) | WHIR Proof ($2^{20}$, KB) | FRI Proof ($2^{20}$, KB) | Prove (ms) | Verify (ms) | Corrupt Rejected |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `1/2` | 32 | **100** | 201 | **125.0** | 251.2 | 0.15 | 0.15 | Yes |
| `1/4` | 64 | **50** | 100 | **62.5** | 125.0 | 0.19 | 0.17 | Yes |
| `1/8` | 128 | **34** | 67 | **42.5** | 83.8 | 0.29 | 0.19 | Yes |

For rate `1/8`, domain sizes halve across rounds (`128 -> 64 -> 32 -> 16`) and WHIR reduces proof size from **83.8 KB** to **42.5 KB** (**1.97x** smaller) while rejecting all corrupted codewords.

![WHIR vs FRI Queries](charts/whir_vs_fri_queries.svg)

![WHIR Folding Rounds](charts/whir_folding_rounds.svg)
