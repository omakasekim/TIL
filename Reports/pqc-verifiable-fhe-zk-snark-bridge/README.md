# Verifiable FHE (vFHE): Ring-to-Field ZK-SNARK Bridge

> **Level:** PhD Year 5

## 1. Technical Overview

FHE protects data confidentiality from an untrusted cloud server, but does not by itself guarantee **computational integrity** (a malicious server could return garbage or evaluate the wrong circuit). **Verifiable FHE (vFHE)** bridges lattice-ring RLWE ciphertexts into prime-field ZK-SNARKs without paying for expensive in-circuit polynomial multiplication:

- **Exact Integer Cyclotomic Lifting:** Rewrites the RLWE equation $c_1(X) \equiv a(X)s(X) + e(X) + \Delta m(X) \pmod{X^d+1, q}$ as an exact identity over $\mathbb{Z}[X]$ using explicit quotient polynomials $k(X)$ and $r(X)$:
  $$a(X)s(X) + e(X) + \Delta m(X) = c_1(X) + k(X)(X^d + 1) + q \cdot r(X)$$
- **Schwartz-Zippel Ring-to-Field Evaluation:** Rather than proving $O(d^2)$ schoolbook products inside R1CS, the prover commits to $(s, e, m, k, r)$, derives a Fiat-Shamir challenge $\alpha \in \mathbb{F}_p$ ($p = 2^{61}-1$), and proves the single scalar identity at $X = \alpha$ using $O(d)$ Horner evaluations plus range checks on every witness polynomial (such as $\|e\|_\infty \le B$).
- **Asymptotic Constraint Reduction:** Collapses R1CS constraint complexity from $O(d^2)$ to $O(d)$, delivering **50.9×** fewer constraints at ring dimension $d=128$.

- **Affine Evaluation:** The same relation proves that a server computed $w \cdot c_{\text{in}} + b$ with one committed weight polynomial $w$ on both halves of the ciphertext.

**What is not here:** no SNARK is generated. The proof carries the witness, and the verifier runs the checks that the circuit would enforce. That makes the check sound, but the proof is neither zero-knowledge nor succinct.

```mermaid
flowchart LR
    RLWE["RLWE Ciphertext in Z_q[X]/(X^d+1)"] --> LIFT["Exact Integer Lift: Quotients k(X), r(X)"]
    LIFT --> COM["Commit to (s, e, m, k, r) & Derive alpha in F_p"]
    COM --> SZ["Schwartz-Zippel Scalar Check at X = alpha + ||e||_inf <= B"]
    SZ --> OK["O(d) SNARK Verification (vs O(d^2) Naive)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-verifiable-fhe-zk-snark-bridge/poc.py
python3 -W error -m unittest discover -s Reports/pqc-verifiable-fhe-zk-snark-bridge -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Ring-to-Field Bridge Scaling Across Ring Dimension $d$ ($q=12289, p=2^{61}-1$)

Constraint counts are estimates, $5d + 4$ for the bridge and $2d^2$ for schoolbook products, not counts from a compiled circuit.

| Ring Dimension ($d$) | Prover Time (ms) | Verifier Time (ms) | vFHE Bridge Constraints ($O(d)$) | Naive In-Circuit ($O(d^2)$) | Constraint Reduction |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `d = 16` | `0.124` | `0.075` | **84** | 512 | **6.1×** |
| `d = 32` | `0.175` | `0.143` | **164** | 2,048 | **12.5×** |
| `d = 64` | `0.477` | `0.164` | **324** | 8,192 | **25.3×** |
| `d = 128` | `1.386` | `0.300` | **644** | 32,768 | **50.9×** |

- **Soundness Check:** The verifier rejects a changed ciphertext coefficient (`tampered_rejected = true`), noise above its own bound, and a proof whose evaluations were invented to satisfy the identity for a random ciphertext (see `test_poc.py`).
- **Affine Evaluation:** The proof for $w \cdot c + b$ verifies, and the result decrypts to $w \cdot m + b$ (`affine_evaluation_verified = true`).

![vFHE Constraint Reduction](charts/vfhe_constraint_reduction.svg)

![vFHE Prover Latency](charts/vfhe_prover_latency.svg)
