# FROST Threshold Schnorr Signatures & Pedersen Distributed Key Generation

> **Level:** PhD Year 4

## 1. Technical Overview

FROST (Flexible Round-Optimized Schnorr Threshold Signatures) allows any $t$-of-$n$ subset of signers to collaboratively produce a standard, constant-size single-key Schnorr signature $(R, z)$ in 2 rounds (or 1 online round with preprocessed nonces) without ever reconstructing the secret key:

- **2-Round Pedersen DKG with Feldman VSS:** Over a prime-order Schnorr subgroup ($q = 2^{61} - 1$, $p = 52q + 1$; a toy size), every participant samples a degree-$(t-1)$ polynomial, broadcasts Feldman commitments $C_{i,k} = g^{a_{i,k}}$ with a proof of knowledge of $a_{i,0}$ (against rogue keys), and verifies incoming shares $g^{f_i(j)} = \prod_k C_{i,k}^{j^k}$ to derive the joint group public key $Y = \prod_i C_{i,0}$.
- **Binding Factors Against Concurrent Forgeries:** Each signer publishes hiding/binding nonce commitments $(D_i, E_i)$ and computes a message-and-session-bound factor $\rho_i = H_1(i, m, B)$, forming $R_i = D_i \cdot E_i^{\rho_i}$ and $R = \prod R_i$. This closes the Drijvers/Wagner subexponential concurrent-signing attack.
- **Identifiable Abort & $O(1)$ Verification:** Each share $z_i = d_i + e_i \rho_i + \lambda_i s_i c \bmod q$ is verified individually against $g^{z_i} = R_i \cdot Y_i^{c \lambda_i}$ before aggregation, attributing any corrupted share to the exact malicious participant ID. The final signature $(R, z)$ verifies identically to a single-party Schnorr signature. A quorum smaller than $t$ gets an error, not a signature.

Schnorr signatures rest on discrete logarithms, so unlike the other reports whose folder name starts with `pqc`, this scheme is not post-quantum.

```mermaid
flowchart LR
    A["2-Round Pedersen DKG + Feldman VSS"] --> B["Joint PubKey Y + Private Shares s_i"]
    B --> C["Round 1: Nonce Commitments (D_i, E_i)"]
    C --> D["Binding Factor rho_i = H1(i, m, B)"]
    D --> E["Round 2: Shares z_i + Individual Verify"]
    E --> F["Aggregate (R, z) -> O(1) Schnorr Verify"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-threshold-signatures-frost-dkg/poc.py
python3 -W error -m unittest discover -s Reports/pqc-threshold-signatures-frost-dkg -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured over the $q = 2^{61} - 1$ Schnorr subgroup across five $(t, n)$ quorums:

| Threshold Config | Pedersen DKG (ms) | 2-Round Sign + Agg (ms) | Schnorr Verify (ms) | Signature Size | Malicious Signer Attributed |
| :--- | ---: | ---: | ---: | ---: | :---: |
| `2-of-3` | 0.43 | 0.18 | **0.031** | 17 B `(R, z)` | Yes |
| `3-of-5` | 0.75 | 0.24 | **0.025** | 17 B `(R, z)` | Yes |
| `5-of-9` | 2.26 | 0.43 | **0.021** | 17 B `(R, z)` | Yes |
| `7-of-13` | 5.16 | 0.57 | **0.024** | 17 B `(R, z)` | Yes |
| `11-of-21` | 21.57 | 0.94 | **0.026** | 17 B `(R, z)` | Yes |

DKG scales as $O(n^2 t)$ (**21.57 ms** at 11-of-21), signing scales linearly ($O(t)$, **0.94 ms**), and verification does the same two exponentiations for every quorum size (**0.021–0.031 ms**).

![FROST DKG vs Sign](charts/frost_dkg_vs_sign.svg)

![FROST Sign vs Verify](charts/frost_sign_vs_verify.svg)
