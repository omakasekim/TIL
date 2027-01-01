# Jolt/Lasso Lookup Argument & Spark Sparse Polynomial Commitment

> **Level:** PhD Year 3

## 1. Technical Overview

Modern zkVM proving systems (Jolt/Lasso) replace arithmetic constraint gadgets for bitwise operations (XOR, AND, range checks) with **decomposable table lookups** and **sparse multilinear polynomial commitments** (Spark):

- **Lasso Decomposable Tables:** Instead of committing to a monolithic $2^{2w}$-entry table for $w$-bit binary ops (e.g., $2^{32}$ entries for 16-bit XOR), Lasso decomposes each operand into $c$ chunks of $b = w/c$ bits and queries $c$ subtables of size $2^{2b}$ (256 entries for $b=4$), recombining the chunk outputs linearly.
- **Offline Memory Checking:** Proves all $m$ subtable reads match initialized table values using Reed-Solomon multiset fingerprints over $(\gamma, \tau)$ checking $\text{Init} \cdot \text{WS} \equiv \text{RS} \cdot \text{Final} \pmod p$, with both challenges derived from every claimed read, so prover work scales as $O(c \cdot m)$ independent of the full table size $2^{2w}$.
- **Spark Sparse MLE Evaluation:** Evaluates a sparse multilinear polynomial of size $N = 2^{\log N}$ with $m \ll N$ nonzeros by decomposing $\widetilde{\mathrm{eq}}(r, \text{idx})$ into two $\sqrt{N}$ half-tables verified via offline memory checking in $O(m + \sqrt{N})$ work instead of $O(N)$.
- **What Is Left Out:** The verifier here sees the claimed reads in the clear. The polynomial commitments and the grand-product argument of the full protocols are not modelled, so the commitment and work columns below are counts by formula.

```mermaid
flowchart LR
    Q["m Lookups (x, y)"] --> D["Chunk Decomposer (c subtables)"]
    D --> MC["Offline Memory Check: Init * WS == RS * Final"]
    MC --> R["Linear Recombination (x XOR y)"]
    S["Sparse MLE (m nonzeros / N)"] --> SP["Spark Split: eq_hi x eq_lo (2*sqrt(N))"]
    SP --> V["O(m + sqrt(N)) Verified Evaluation"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-jolt-lasso-spark-sparse-polynomial/poc.py
python3 -W error -m unittest discover -s Reports/zk-jolt-lasso-spark-sparse-polynomial -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Lasso Prover Commitments vs. Full Table Size (128 XOR Lookups, 4-bit Subtables)

| Word Size | Subtables ($c$) | Full Table Size | Lasso Prover Commits | Elapsed Time (ms) |
| :--- | ---: | ---: | ---: | ---: |
| `8-bit` | 2 | $2^{16}$ | **1,024** | `1.045` |
| `12-bit` | 3 | $2^{24}$ | **1,536** | `1.072` |
| `16-bit` | 4 | $2^{32}$ | **2,048** | `1.477` |
| `20-bit` | 5 | $2^{40}$ | **2,560** | `1.759` |

### 3.2 Spark Sparse MLE vs. Dense MLE Prover Work ($m = 64$ nonzeros)

| Domain Size $N$ | Dense Work $O(N)$ | Spark Work $O(m + \sqrt{N})$ | Speedup Factor |
| :--- | ---: | ---: | ---: |
| `N = 2^10` (1,024) | 1,024 | **192** | `5.33x` |
| `N = 2^12` (4,096) | 4,096 | **256** | `16.00x` |
| `N = 2^14` (16,384) | 16,384 | **384** | `42.67x` |
| `N = 2^16` (65,536) | 65,536 | **640** | **`102.40x`** |

- **Soundness Verification:** A prover who lies about one output and adjusts the matching read fails the Reed-Solomon multiset fingerprint invariant (`tampered_rejected = true`).

![Spark vs Dense Work](charts/spark_vs_dense_work.svg)

![Lasso Prover Commitments](charts/lasso_prover_commits.svg)
