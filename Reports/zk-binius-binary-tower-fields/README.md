# Binius: Binary Tower Fields & Small-Field Multilinear Packing

> **Level:** PhD Year 5

## 1. Technical Overview

Binius eliminates the embedding overhead of prime-field SNARKs on bitwise and byte-oriented workloads (such as SHA-256, Keccak, and AES) by committing directly over characteristic-2 **binary tower fields** $\mathcal{T}_0 = \mathbb{F}_2 \subset \mathcal{T}_1 \subset \mathcal{T}_2 \subset \mathcal{T}_3 \subset \mathcal{T}_4 = \mathbb{F}_{2^{16}}$:

- **Recursive Fan-Paar / Wiedemann Tower:** Each level is constructed as $\mathcal{T}_k = \mathcal{T}_{k-1}[X_k] / (X_k^2 + X_{k-1} X_k + 1)$, enabling exact recursive Karatsuba multiplication and norm-conjugate inversion with zero prime-modulus reduction.
- **Zero-Overhead Small-Field Packing:** $2^{k-j}$ subfield elements in $\mathcal{T}_j$ pack losslessly into a single $\mathcal{T}_k$ extension word (e.g., 16 bits of $\mathcal{T}_0$ per $\mathcal{T}_4$ word), yielding up to **256×** witness memory savings over 256-bit elliptic-curve scalar fields.
- **Characteristic-2 Multilinear Sumcheck:** Evaluates multilinear extensions using $1 - r = 1 \oplus r$ and proves quadratic gate relations $\sum_{x \in \{0,1\}^s} (A(x)\cdot B(x) \oplus C(x)) = 0$ via degree-2 Lagrange interpolation over $(0, 1, X_k)$.

```mermaid
flowchart LR
    W["Small-Field Witness (T0..T3)"] --> PK["Lossless Packing into T4 = GF(2^16)"]
    PK --> MLE["Char-2 Multilinear Extension"]
    MLE --> SC["s-Round Fiat-Shamir Sumcheck"]
    SC --> V["Verifier: 0-1-Alpha Interpolation + MLE Opening"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-binius-binary-tower-fields/poc.py
python3 -W error -m unittest discover -s Reports/zk-binius-binary-tower-fields -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Witness Footprint for 1,024 Small-Field Values

| Witness Subfield | Bit-Width | Binius Packed (Bytes) | 64-bit Goldilocks (Bytes) | 256-bit Prime Field (Bytes) | Savings vs 256-bit |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `1-bit (T0)` | 1 | **128** | 8,192 | 32,768 | **256.0×** |
| `2-bit (T1)` | 2 | **256** | 8,192 | 32,768 | **128.0×** |
| `4-bit (T2)` | 4 | **512** | 8,192 | 32,768 | **64.0×** |
| `8-bit (T3)` | 8 | **1,024** | 8,192 | 32,768 | **32.0×** |

### 3.2 Binary-Tower Sumcheck Scaling over $\mathcal{T}_4 = \mathbb{F}_{2^{16}}$

| Hypercube Size ($N = 2^s$) | Prover Time (ms) | Verifier Time (ms) | Proof Size (Bytes) |
| :--- | ---: | ---: | ---: |
| `2^6 (64)` | `0.534` | `0.173` | 42 |
| `2^7 (128)` | `0.740` | `0.260` | 48 |
| `2^8 (256)` | `1.508` | `0.436` | 54 |
| `2^9 (512)` | `3.413` | `0.808` | 60 |

- **Soundness Check:** Flipping a single bit in $C(x)$ causes the verifier to reject (`tampered_rejected = true`).

![Binius Tower Packing Footprint](charts/tower_packing_footprint.svg)

![Binius Sumcheck Prover Latency](charts/binius_sumcheck_latency.svg)
