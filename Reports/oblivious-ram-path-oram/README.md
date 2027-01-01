# Oblivious RAM: Path ORAM Tree, Stash Eviction & Access-Pattern Indistinguishability

> **Level:** PhD Year 1

## 1. Technical Overview

Even when outsourced storage is encrypted, memory access patterns leak sensitive information (e.g., search indices, control flow, or hotspot keys). **Path ORAM** (Stefanov et al.) hides the access pattern with $O(\log N)$ bandwidth overhead:

- **Tree Invariant & Position Map:** Data blocks are stored in a binary tree of height $L = \lceil \log_2 N \rceil$ with $Z$-block buckets. The client maintains a position map `pos[id] -> leaf`, preserving the invariant that block `id` always resides somewhere on the path from the root to `pos[id]` (or in the small client stash).
- **Read-Remap-Evict Protocol:** Every read or write fetches the entire path to `old_leaf` into the client stash, remaps `pos[id]` to a fresh uniformly random `new_leaf`, and greedily evicts stash blocks as deep as possible along `old_leaf`'s path from leaf up to root.
- **Obliviousness:** Because every block is remapped to an independent uniform leaf upon access, the server sees an i.i.d. uniform sequence of leaf paths regardless of whether the workload is a 100% single-block hotspot or a sequential scan.

```mermaid
flowchart LR
    Req["Client Access(op, block_id)"] --> Pos["Lookup old_leaf = pos[block_id]; Remap to Uniform new_leaf"]
    Pos --> Read["Fetch Entire Root-to-old_leaf Path into Stash"]
    Read --> Mut["Read/Update block_id in Stash"]
    Mut --> Evict["Greedy Leaf-to-Root Eviction (Z blocks/bucket)"]
    Evict --> Server["Write Encrypted Path Back to Tree"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/oblivious-ram-path-oram/poc.py
python3 -W error -m unittest discover -s Reports/oblivious-ram-path-oram -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Client Stash Size vs. Bucket Capacity `Z` (`N = 128` blocks, 528 accesses, 20 seeds)

| Bucket Size `Z` | Mean p95 Stash (blocks) | Mean Max Stash (blocks) | Largest Stash in Any Run |
| :--- | ---: | ---: | ---: |
| `Z = 2` | 3.70 | 7.10 | 14 |
| `Z = 3` | 0.55 | 3.95 | 8 |
| `Z = 4` | **0.00** | 2.35 | 6 |
| `Z = 5` | **0.00** | **1.35** | 5 |

Larger buckets leave fewer blocks in the stash. The tree has as many leaves as there are blocks, so even `Z = 2` stays small at this size.

### 3.2 Bandwidth per Access: Path ORAM (`Z = 4`) vs. Linear Scan & Leaf Uniformity

| Database Size `N` | Path ORAM `2Z(L+1)` (blocks) | Linear Scan `O(N)` (blocks) |
| :--- | ---: | ---: |
| `N = 32` | 48 | 32 |
| `N = 64` | **56** | 64 |
| `N = 128` | **64** | 128 |
| `N = 256` | **72** | 256 |
| `N = 512` | **80** | 512 |

Under 640 accesses on `N = 32`, the Total Variation Distance (TVD) of server-observed leaf accesses from uniform is **0.0875** for a 100% single-block hotspot and **0.0797** for a sequential scan. 640 perfectly uniform draws over 32 leaves give **0.0874** on average, so neither workload can be told from uniform by its leaf counts.

![Path ORAM Stash by Z](charts/path_oram_stash_by_z.svg)

![Path ORAM Bandwidth Scaling](charts/path_oram_bandwidth_scaling.svg)
