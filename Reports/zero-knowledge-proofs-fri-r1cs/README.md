# Zero-Knowledge Proofs: R1CS Circuits, Fiat-Shamir Schnorr & FRI Folding

> **Level:** PhD Year 1

## 1. Technical Overview

Zero-Knowledge (ZK) proof systems allow a prover to convince a verifier that a statement is true without revealing the secret witness. This module implements three foundational cryptographic primitives over finite fields from first principles:

- **Rank-1 Constraint System (R1CS):** Compiles arithmetic circuits (here $f(x) = x^3 + x + 5 = \text{out}$) into matrix-vector constraints $(A \cdot w) \circ (B \cdot w) = (C \cdot w)$, separating witness generation from algebraic verification.
- **Non-Interactive Schnorr Proof (Fiat-Shamir Transform):** Converts a 3-move $\Sigma$-protocol proving knowledge of $x$ in $y = g^x \bmod p$ (over a verified prime-order subgroup $q = 10^9 + 7$, $p = 44q + 1$) into a non-interactive proof by deriving the verifier challenge $c = H(g \parallel y \parallel r \parallel m) \bmod q$.
- **FRI (Fast Reed-Solomon IOP of Proximity):** Proves that a committed evaluation table over a multiplicative subgroup of $\mathbb{F}_{65537}$ is close to a low-degree polynomial by recursively splitting into even/odd components and folding with Fiat-Shamir challenge $\beta$ in $O(\log d)$ rounds, achieving $O(\log^2 N)$ STARK proof size.

```mermaid
flowchart LR
    W["Secret Witness x"] --> R1CS["R1CS Matrices (A·w) ∘ (B·w) = C·w"]
    W --> Sch["Fiat-Shamir Schnorr (r = g^k, s = k + cx mod q)"]
    Poly["Low-Degree Poly f(X) over GF(65537)"] --> FRI["FRI Split-and-Fold (log d rounds)"]
    FRI --> Const["Constant Layer Check + Merkle Queries"]
    R1CS --> V["Verifier: Complete & Sound"]
    Sch --> V
    Const --> V
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zero-knowledge-proofs-fri-r1cs/poc.py
python3 -W error -m unittest discover -s Reports/zero-knowledge-proofs-fri-r1cs -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Soundness & Completeness Matrix

| Protocol | Honest Witness / Codeword | Forged Witness / Tampered Codeword |
| :--- | :---: | :---: |
| **R1CS** ($x^3 + x + 5 = 35$) | Accepted (`x = 3`) | Rejected (`x = 4`) |
| **Fiat-Shamir Schnorr** ($\mathbb{Z}_p^*$) | Accepted | Rejected (`s + 1 mod q`) |
| **FRI Folding** ($\mathbb{F}_{65537}$, blowup $4\times$) | Accepted (constant final layer) | Rejected (single tampered point) |

### 3.2 FRI Polylogarithmic Proof Size Scaling (Blowup = 4x, 8 Queries)

| Polynomial Degree `d` | Domain Size `N = 4d` | FRI Proof Size (KiB) |
| :--- | ---: | ---: |
| `d = 8` | 32 | **2.62** |
| `d = 16` | 64 | **4.00** |
| `d = 32` | 128 | **5.62** |
| `d = 64` | 256 | **7.50** |
| `d = 128` | 512 | **9.62** |

![FRI Proof Size Scaling](charts/fri_proof_size_scaling.svg)

![ZK Soundness Checks](charts/zk_soundness_checks.svg)
