# MPC-in-the-Head (IKOS), Ligero & VOLE-in-the-Head

> **Level:** PhD Year 5

## 1. Technical Overview

Symmetric-key and coding-based post-quantum zero-knowledge proofs avoid elliptic-curve pairings and structured reference strings by compiling interactive protocols via Fiat-Shamir. The three provers here show the same statement, "I know $x_i, y_i$ with $x_i y_i = z_i$" for public $z_i$, and each verifier sees only the proof and the $z_i$:

- **MPC-in-the-Head (IKOS):** The prover simulates an $N$-party additive secret-sharing MPC evaluation of the circuit "in its head," commits to all $N$ party views, and opens $N-1$ views selected by the verifier. Every gate is checked against a random triple $(a, b, c)$. Soundness error per repetition is $1/N$, with seed-tree compression reducing communication.
- **Ligero (Reed-Solomon Proximity):** Arranges the witness into an $m \times k$ matrix, encodes each row with a Reed-Solomon code, commits to the columns in a Merkle tree, and verifies two random combinations, one of the rows and one of the gate polynomials $x(X) y(X) - z(X)$, against spot-checked column openings.
- **VOLE-in-the-Head (QuickSilver-Style):** Commits to correlated Vector Oblivious Linear Evaluation (VOLE) MACs $Q_w = M_w + \Delta \cdot w$ and batches all multiplication gates $x_i y_i = z_i$ into a single degree-2 check $B = A_0 + \Delta A_1$ of two field elements, where the $\Delta^2 (x_i y_i - z_i)$ term vanishes identically for valid witnesses. The **gate check costs $O(1)$ proof bytes** (two elements); committing to the witness still costs 8 bytes per gate.

```mermaid
flowchart LR
    C["Arithmetic Circuit (x_i * y_i = z_i)"] --> MPC["MPCitH: N-Party Views, Open N-1"]
    C --> LIG["Ligero: RS-Encoded Rows + Column Spot Checks"]
    C --> VOLE["VOLEitH: Q = M + Delta*w, Batch B == A0 + Delta*A1"]
    VOLE --> O1["O(1) Gate Check (A0, A1), 8 B per Gate for the Witness"]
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
| `16 gates` | 432 | 2,172 | **248** | `1.435` | `40.024` | **`0.368`** |
| `64 gates` | 1,392 | 2,556 | **632** | `5.002` | `43.132` | **`1.060`** |
| `128 gates` | 2,672 | 3,068 | **1,144** | `9.298` | `46.007` | **`1.927`** |
| `256 gates` | 5,232 | 4,092 | **2,168** | `21.110` | `58.410` | **`3.969`** |

- **What the Sizes Mean:** They are the bytes of the produced proofs: 20 per gate for MPCitH and 8 per gate for VOLEitH on top of a small fixed part, and for Ligero (8 of 128 columns opened) a larger fixed part plus 8 per gate, so Ligero passes MPCitH between 128 and 256 gates.
- **Soundness per Run:** MPCitH and VOLEitH run one repetition with 16 leaves, which a cheating prover survives with probability about 1/16 and 2/16. Reaching 128 bits takes dozens of parallel repetitions, which multiply these sizes.
- **Soundness Check:** A false gate output among 32 gates is rejected by all three verifiers (`bad_gate_rejected = true`).

![Proof Size Comparison](charts/proof_size_comparison.svg)

![VOLEitH Prover Latency](charts/voleith_prover_latency.svg)
