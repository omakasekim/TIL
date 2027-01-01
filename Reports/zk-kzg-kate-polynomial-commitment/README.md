# KZG (Kate-Zaverucha-Goldberg) Polynomial Commitment Scheme

> **Level:** PhD Year 3

## 1. Technical Overview

The KZG polynomial commitment scheme enables a prover to commit to a degree-$d$ polynomial $f(X) \in \mathbb{F}_r[X]$ as a single group element $C = [f(\tau)]_1$ and open evaluations at arbitrary points with constant $O(1)$ proof size and $O(1)$ pairing verification:

- **Trusted Setup (SRS):** Publishes powers $\{[\tau^i]_1\}_{i=0}^d$ and $[\tau]_2$ for a secret $\tau \in \mathbb{F}_r$ (toxic waste discarded after setup).
- **Single-Point Opening:** Because $(X - z) \mid (f(X) - f(z))$, the prover computes the quotient polynomial $q(X) = \frac{f(X) - y}{X - z}$ and outputs the single group element $\pi = [q(\tau)]_1$. The verifier checks the bilinear pairing equation:
  $$e(C - [y]_1, G_2) \stackrel{?}{=} e(\pi, [\tau]_2 - [z]_2)$$
- **Multi-Point Batch Opening:** Opens $k$ distinct points $S = \{z_1, \dots, z_k\}$ with a **single** proof element $\pi = [q(\tau)]_1$ where $q(X) = (f(X) - I_S(X)) / Z_S(X)$, achieving $k\times$ proof compression.
- **Modelled Pairing:** The group is the order-65,537 subgroup of $\mathbb{Z}_{917519}^*$, and the pairing $e(g^a, g^b) = g^{ab}$ is read from a table of all discrete logarithms. The algebra of the scheme is exact, but the group is far too small to be secure, and the verify times below hold table lookups instead of an elliptic-curve pairing.

```mermaid
flowchart LR
    SRS["Trusted Setup SRS: [tau^i]_1, [tau]_2"] --> C["Commit C = [f(tau)]_1 (O(d))"]
    C --> O["Open q(X) = (f(X)-y)/(X-z) -> pi = [q(tau)]_1"]
    O --> V["Pairing Check e(C-[y]_1, G2) == e(pi, [tau]_2-[z]_2) (O(1))"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-kzg-kate-polynomial-commitment/poc.py
python3 -W error -m unittest discover -s Reports/zk-kzg-kate-polynomial-commitment -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Commit/Open $O(d)$ vs. Constant $O(1)$ Verification ($\mathbb{F}_{65537}$, subgroup $P = 917519$)

| Polynomial Degree $d$ | Commit Time (ms) | Open Time (ms) | Verify Time (ms) | Proof Size (Group Elems) |
| :--- | ---: | ---: | ---: | ---: |
| `d = 16` | `0.016` | `0.027` | **`0.005`** | `1` |
| `d = 64` | `0.034` | `0.054` | **`0.004`** | `1` |
| `d = 256` | `0.132` | `0.191` | **`0.004`** | `1` |
| `d = 1024` | `0.518` | `0.782` | **`0.004`** | `1` |

### 3.2 Multi-Point Batch Opening Compression ($d = 128$)

| Opened Points ($k$) | Individual Proofs | KZG Batch Proof | Compression Factor |
| :--- | ---: | ---: | ---: |
| `k = 1` | 1 | **1** | `1x` |
| `k = 4` | 4 | **1** | `4x` |
| `k = 8` | 8 | **1** | `8x` |
| `k = 16` | 16 | **1** | **`16x`** |

![KZG Commit Open Verify](charts/kzg_commit_open_verify.svg)

![KZG Batch Compression](charts/kzg_batch_compression.svg)
