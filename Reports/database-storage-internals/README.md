# Graduate Database & Storage Internals: LSM-Tree Amplification & MVCC Snapshot Isolation

> **Level:** Master's Year 1

## 1. Technical Overview

1. **LSM-Tree RUM Trade-Off (Read / Update / Memory-Space Amplification):**
   - Buffers random writes into an in-memory `MemTable` and flushes immutable sorted `SSTables`, converting random writes into sequential I/O.
   - **Per-SSTable Bloom Filters** filter out negative point lookups without touching disk.
   - **Compaction** merges overlapping SSTables to reclaim overwritten versions (reducing space amplification back toward `1.0x`) at the cost of write amplification.
2. **MVCC Snapshot Isolation (SI) vs. Serializable Snapshot Isolation (SSI):**
   - SI avoids reader-writer blocking and aborts direct write-write conflicts (First-Committer-Wins), but remains vulnerable to **Write Skew** (e.g., two concurrent transactions read the same rows and each update a different one, violating a cross-row invariant).
   - SSI tracks read-set versions (`rw`-antidependencies) and aborts the conflicting transaction (`ABORT_SSI_WRITE_SKEW`).

```mermaid
flowchart LR
    W["Put(k, v)"] --> M["MemTable"] -->|"Flush"| L0["L0 SSTables + Bloom Filters"] -->|"Compaction"| L1["L1 Merged SSTable (Space Amp ~1.0x)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/database-storage-internals/poc.py
python3 -W error -m unittest discover -s Reports/database-storage-internals -v
```

---

## 3. Benchmark Results & Visual Analysis

| Metric | Baseline / Before | Optimized / After | Delta |
| :--- | ---: | ---: | :--- |
| Negative Point Lookups (500 absent keys) | 8,500 SSTable probes (No Bloom) | **106 probes (With Bloom)** | **-98.75% disk probes** |
| LSM Space Amplification | 4.33x (pre-compaction) | **1.00x (post-compaction)** | Reclaimed stale versions (`write_amp = 1.06x`) |
| MVCC Write-Skew (`doc_A + doc_B >= 1`) | SI: **Allowed anomaly (`0+0`)** | SSI: **Blocked (`ABORT_SSI_WRITE_SKEW`)** | Serializability preserved |

![LSM Bloom Read Amplification](charts/lsm_bloom_read_amp.svg)

![LSM Compaction Amplification](charts/lsm_compaction_amplification.svg)
