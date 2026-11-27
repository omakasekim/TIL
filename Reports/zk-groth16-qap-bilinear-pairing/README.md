# Groth16 zk-SNARK: R1CS, QAP & Bilinear Pairing Verification

> **Level:** PhD Year 4

## 1. Technical Overview

Groth16 achieves the smallest known non-interactive zero-knowledge proof size (3 group elements: $A \in \mathbb{G}_1$, $B \in \mathbb{G}_2$, $C \in \mathbb{G}_1$) and constant-time verification independent of circuit size:

- **R1CS to QAP Compilation:** An arithmetic circuit of $m$ multiplicative gates is encoded as Rank-1 Constraint matrices $(A, B, C)$ and compiled via Lagrange interpolation over $\mathbb{F}_r$ into wire polynomials $U_i(x), V_i(x), W_i(x)$ and vanishing polynomial $Z(x) = \prod_{k=1}^m (x - k)$. A valid witness $w$ satisfies $A(x)B(x) - C(x) = H(x)Z(x)$.
- **Supersingular Bilinear Pairing:** Over $E(\mathbb{F}_{12107}): y^2 = x^3 + x$ ($p \equiv 3 \pmod 4$, prime subgroup $r = 1009 \mid p + 1$), the distortion map $\phi(x, y) = (-x, i\cdot y)$ into $\mathbb{F}_{p^2}$ and Miller's algorithm with final exponentiation $(p^2 - 1)/r$ realize a non-degenerate Tate pairing $e: \mathbb{G}_1 \times \mathbb{G}_2 \to \mathbb{G}_T$.
- **Constant-Size Proof & Zero-Knowledge Blinding:** Trusted setup binds toxic waste $(\tau, \alpha, \beta, \gamma, \delta)$ into the proving/verifying keys. The prover blinds $(A, B, C)$ with random scalars $(r, s)$ so repeated proofs for the same witness are unlinkable, while the verifier checks one pairing equation: $e(A, B) = e(\alpha, \beta) \cdot e(\text{IC}, \gamma) \cdot e(C, \delta)$.

```mermaid
flowchart LR
    A["Arithmetic Circuit (R1CS)"] --> B["Lagrange Interpolation (QAP)"]
    B --> C["Trusted Setup (tau, alpha, beta, gamma, delta)"]
    C --> D["Prover: H(x) = (AB-C)/Z + MSM + Blinding (r,s)"]
    D --> E["3-Element Proof (A, B, C)"]
    E --> F["Verifier: 3 Tate Pairings O(1)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-groth16-qap-bilinear-pairing/poc.py
python3 -W error -m unittest discover -s Reports/zk-groth16-qap-bilinear-pairing -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured over $E(\mathbb{F}_{12107})$ with prime subgroup $r = 1009$ across R1CS constraint counts $m \in \{4, 8, 12, 16\}$:

| R1CS Constraints (`m`) | Wires | Trusted Setup (ms) | Prover (ms) | Verifier (ms) | Proof Elements | Pairings | Tamper Rejected |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `m = 4` | 6 | 1.64 | 0.92 | **0.50** | 3 | 3 | Yes |
| `m = 8` | 10 | 2.23 | 1.58 | **0.50** | 3 | 3 | Yes |
| `m = 12` | 14 | 2.60 | 2.27 | **0.48** | 3 | 3 | Yes |
| `m = 16` | 18 | 3.25 | 2.84 | **0.47** | 3 | 3 | Yes |

Prover latency grows linearly from **0.92 ms** to **2.84 ms** as constraints quadruple, while verification remains strictly constant at **0.47–0.50 ms** (3 pairings and 3 group elements). Both public-output tampering and forged proof elements are rejected.

![Groth16 Prover vs Verifier](charts/groth16_prover_vs_verifier.svg)

![Groth16 Phase Breakdown](charts/groth16_phase_breakdown.svg)
