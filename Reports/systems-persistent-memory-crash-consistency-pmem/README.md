# Persistent Memory (PMEM) Crash Consistency: `CLWB`/`SFENCE` & Undo Logging

> **Level:** PhD Year 3

## 1. Technical Overview

Byte-addressable Non-Volatile Memory (NVM / PMEM) sits behind volatile CPU write-back caches whose lines may be evicted to persistent media in **arbitrary order**, causing silent data corruption on power failure unless explicit persistence barriers are enforced:

- **Out-of-Order Cache Eviction:** Simply issuing stores (`A -= 100; B += 100`) or even `CLWB` without `SFENCE` allows the memory controller to persist `acct_a` before `acct_b` (or data before the undo log), breaking atomicity on crash.
- **Strict Undo-Log Protocol (`CLWB` + `SFENCE`):** Enforces a 4-phase durability order:
  1. Write undo records `(undo_a, undo_b)` $\to$ `CLWB` $\to$ `SFENCE`
  2. Set `undo_valid = 1` $\to$ `CLWB` $\to$ `SFENCE`
  3. Mutate live data `(acct_a, acct_b)` $\to$ `CLWB` $\to$ `SFENCE`
  4. Clear `undo_valid = 0` $\to$ `CLWB` $\to$ `SFENCE`
- **Crash-Injection Verification:** Enumerating every NVM image a power failure can leave at each instruction boundary shows **0% corruption** for the strict protocol (all 40 crash states recover cleanly to either `(1000, 1000)` or `(900, 1100)`).

```mermaid
flowchart LR
    S1["1. Store Undo Log + CLWB + SFENCE"] --> S2["2. Store undo_valid=1 + CLWB + SFENCE"]
    S2 --> S3["3. Mutate Live Data + CLWB + SFENCE"]
    S3 --> S4["4. Clear undo_valid=0 + CLWB + SFENCE"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-persistent-memory-crash-consistency-pmem/poc.py
python3 -W error -m unittest discover -s Reports/systems-persistent-memory-crash-consistency-pmem -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Power-Fail Crash Injection Across Persistence Protocols (Atomicity Invariant `A + B == 2000`)

| Protocol | `CLWB` Ops | `SFENCE` Ops | Crash States Tested | Corrupted States | Corruption Rate (%) | Est. Latency (ns) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `naive_inplace` | 0 | 0 | 6 | 3 | `50.00%` | `8` |
| `clwb_no_sfence` | 6 | 0 | 206 | 116 | `56.31%` | `264` |
| `undo_log_clwb_sfence` | 6 | 4 | 40 | **0** | **`0.00%`** | `744` |

Each state is one distinct NVM image at one instruction boundary. The corruption rate is the share of these images, not the probability of a real crash.

![PMEM Corruption Rate](charts/pmem_corruption_rate.svg)

![PMEM Latency Overhead](charts/pmem_latency_overhead.svg)
