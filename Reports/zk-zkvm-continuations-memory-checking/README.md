# zkVM Continuations & Offline Read/Write Memory Checking

> **Level:** PhD Year 5

## 1. Technical Overview

Proving long general-purpose VM executions monolithically exhausts prover RAM and serializes proving time. Modern zkVMs solve this by combining **continuations** with **offline memory checking**:

- **Fixed-Size Continuation Segments:** A long execution trace is partitioned into $K$ independent fixed-cycle shards, each binding its initial and final architectural state (`PC`, register digest) so segments can be proven in parallel. The verifier checks that the first segment starts from the known initial state and that every other one starts where the previous one ended.
- **Offline Memory Checking (Spice / Lasso Style):** Every memory access records a `(addr, val, timestamp)` tuple into a Read Set ($RS$) and Write Set ($WS$) with strictly increasing timestamps; a load must write back the value it read. Global RAM consistency across all shards reduces to a single multiset grand-product equality over $\mathbb{F}_p$:
  $$\prod_{t \in IS} H_{\alpha,\gamma}(t) \cdot \prod_{t \in WS} H_{\alpha,\gamma}(t) \equiv \prod_{t \in RS} H_{\alpha,\gamma}(t) \cdot \prod_{t \in FS} H_{\alpha,\gamma}(t) \pmod{p}$$
- **Cross-Segment Homomorphism:** Each shard independently computes its partial grand products $\prod RS_i$ and $\prod WS_i$; the aggregator multiplies them in $O(K)$ field operations without re-inspecting individual RAM accesses. The challenges $(\alpha, \gamma)$ are derived from commitments to all memory logs, so no access can be chosen after they are known.
- **Scope:** The receipts are computed in the clear. The SNARK that would prove each segment's instructions and products is not modelled, so "proving" below means hashing and fingerprinting the memory log.

```mermaid
flowchart LR
    T["960-Cycle zkVM Trace"] --> S0["Shard 0 (state_0 -> state_1)"]
    T --> S1["Shard 1 (state_1 -> state_2)"]
    T --> SK["Shard K-1 (state_{K-1} -> final)"]
    S0 --> GP["Cross-Shard Grand Product: prod(IS)*prod(WS) == prod(RS)*prod(FS)"]
    S1 --> GP
    SK --> GP
    GP --> V["Verified Continuation Receipt"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-zkvm-continuations-memory-checking/poc.py
python3 -W error -m unittest discover -s Reports/zk-zkvm-continuations-memory-checking -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Monolithic vs. Sharded Continuation Proving (960 Cycles, 16-Word RAM)

Peak RAM is an estimate at an assumed 4 KB of trace per cycle. The makespan is computed for one worker per segment: the slowest segment plus the measured aggregation.

| Partitioning Strategy | Shards ($K$) | Peak Cycles / Shard | Estimated Peak RAM (KB) | Parallel Makespan (ms) | Total CPU Time (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `Monolithic (960)` | 1 | 960 | 3,840 | `0.914` | `0.879` |
| `4 Shards (240)` | 4 | 240 | 960 | `0.263` | `0.887` |
| `8 Shards (120)` | 8 | 120 | 480 | `0.154` | `0.880` |
| `16 Shards (60)` | 16 | 60 | **240** | **`0.128`** | `0.978` |

- **Soundness Check:** Forging a single memory read value in any shard breaks the global multiset grand product and is rejected (`forged_read_rejected = true`).

![Continuation Peak Prover RAM](charts/continuation_peak_ram.svg)

![Continuation Latency](charts/continuation_latency.svg)
