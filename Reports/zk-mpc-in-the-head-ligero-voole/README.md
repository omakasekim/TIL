# MPC-in-the-Head (IKOS), Ligero & VOLE-in-the-Head

> **Level:** PhD Year 5

## 1. Technical Overview

Symmetric-key and coding-based post-quantum zero-knowledge proofs avoid elliptic-curve pairings and structured reference strings by compiling interactive protocols via Fiat-Shamir:

- **MPC-in-the-Head (IKOS):** The prover simulates an $N$-party additive secret-sharing MPC evaluation of the circuit "in its head," commits to all $N$ party views, and opens $N-1$ views selected by the verifier. Soundness error per repetition is $1/N$, with seed-tree compression reducing communication.
- **Ligero (Reed-Solomon Proximity):** Arranges the witness into an $m \times k$ matrix, applies a linear-time Reed-Solomon code to each row, commits to columns, and verifies a random linear combination against spot-checked column openings.
- **VOLE-in-the-Head (QuickSilver-Style):** Commits to correlated Vector Oblivious Linear Evaluation (VOLE) MACs $Q_w = M_w + \Delta \cdot w$ and batches all multiplication gates $x_i y_i = z_i$ into a single degree-2 check $B = A_0 + \Delta A_1$, where the $\Delta^2 (x_i y_i - z_i)$ term vanishes identically for valid witnesses—achieving **$O(1)$ gate-verification proof overhead** independent of circuit size.

```mermaid
flowchart LR
    C["Arithmetic Circuit (x_i * y_i = z_i)"] --> MPC["MPCitH: N-Party Views, Open N-1"]
    C --> LIG["Ligero: RS-Encoded Rows + Column Spot Checks"]
    C --> VOLE["VOLEitH: Q = M + Delta*w, Batch B == A0 + Delta*A1"]
    VOLE --> O1["O(1) Gate Verification Overhead (272 B)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-mpc-in-the-head-ligero-voole/poc.py
python3 -W error -m unittest discover -s Reports/zk-mpc-in-the-head-ligero-voole -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Proof Size & Prover Latency Across Circuit Sizes

| Circuit Gates | MPCitH ($N=16$) Bytes | Ligero RS Bytes | VOLEitH Bytes | MPCitH (ms) | Ligero (ms) | VOLEitH (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `16 gates` | 512 | 736 | **272** | `0.266` | `0.181` | **`0.035`** |
| `64 gates` | 1,088 | 1,312 | **272** | `0.859` | `0.611` | **`0.109`** |
| `128 gates` | 1,856 | 2,080 | **272** | `2.245` | `1.428` | **`0.210`** |
| `256 gates` | 3,392 | 3,616 | **272** | `3.136` | `2.256` | **`0.370`** |

- **Soundness Check:** Corrupting a single multiplication gate output causes the VOLEitH batch verifier to fail (`bad_gate_rejected = true`).

![Proof Size Comparison](charts/proof_size_comparison.svg)

![VOLEitH Prover Latency](charts/voleith_prover_latency.svg)
