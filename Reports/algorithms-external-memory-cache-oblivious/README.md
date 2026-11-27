# Algorithms: External-Memory & Cache-Oblivious Layouts (vEB Tree & Transpose)

> **Level:** Master's Year 2

## 1. Technical Overview

Cache-aware algorithms (like B-Trees or manually tuned tiled loops) require hardcoding the hardware cache-line size $B$ and cache capacity $M$, losing optimality across multi-level hierarchies (L1, L2, L3, SSD pages). **Cache-Oblivious Algorithms** (Frigo, Leiserson, Prokop, Ramachandran) achieve asymptotically optimal block transfers across **every level of the memory hierarchy simultaneously** without knowing $B$ or $M$:

1. **van Emde Boas (vEB) Static Search Tree Layout:** Recursively splits a binary tree of height $h$ into a top subtree of height $\lfloor h/2 \rfloor$ and $2^{\lfloor h/2 \rfloor}$ bottom subtrees of height $\lceil h/2 \rceil$, laying each subtree out contiguously in memory. At the recursion level where subtree size fits inside an unknown block size $B$, every root-to-leaf search incurs optimal $O(\log_B N)$ block transfers—beating standard BFS/Eytzinger heap order ($O(\log_2 N)$).
2. **Cache-Oblivious Recursive Matrix Transpose:** Recursively bisects the larger matrix dimension until submatrices fit in cache, achieving optimal $O(N^2 / B)$ block transfers vs. $O(N^2)$ for naive column-strided transpose.

```mermaid
flowchart LR
    Tree["Height-h Binary Search Tree"] --> Split["Split at h/2: Top Subtree + 2^(h/2) Bottom Subtrees"]
    Split -->|"Recurse"| Mem["Contiguous vEB Memory Array"]
    Mem -->|"Unknown Block Size B"| Opt["Optimal O(log_B N) Block Transfers at ALL Cache Levels"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a `BlockCacheSim` LRU external-memory simulator, exact `compute_veb_permutation` vs. `build_bfs_tree` on an 8,191-key binary search tree across unknown block sizes $B \in \{4, 8, 16, 32\}$, and `transpose_cache_oblivious` vs. `transpose_naive` across $N \in \{16, 32, 48, 64\}$.
- [`test_poc.py`](test_poc.py): Verifies that `compute_veb_permutation` produces a valid bijection, achieves `> 40%` fewer block transfers than BFS at $B = 16$, and confirms `> 3×` fewer misses for cache-oblivious transpose at $N = 64$.

```bash
uv run --python 3.12 python -W error Reports/algorithms-external-memory-cache-oblivious/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/algorithms-external-memory-cache-oblivious -v
```

---

## 3. Benchmark Results & Visual Analysis

### Static Search Tree Block Transfers (8,191 Keys, 400 Queries)

| Unknown Block Size ($B$) | BFS Heap Layout (Avg I/Os) | vEB Cache-Oblivious (Avg I/Os) | I/O Reduction |
| :--- | ---: | ---: | ---: |
| `B=4` | 10.80 | **7.68** | **1.41×** |
| `B=8` | 9.94 | **5.54** | **1.79×** |
| `B=16` | 9.03 | **4.47** | **2.02×** |
| `B=32` | 8.06 | **3.65** | **2.21×** |

### Matrix Transpose Block Misses ($B = 8, M = 16$ Blocks)

| Matrix Size ($N$) | Naive Row-Major Misses | Cache-Oblivious Misses | Miss Reduction |
| :--- | ---: | ---: | ---: |
| `N=16` | 288 | **64** | **4.50×** |
| `N=32` | 1,152 | **256** | **4.50×** |
| `N=48` | 2,592 | **1,108** | **2.34×** |
| `N=64` | 4,608 | **1,024** | **4.50×** |

![vEB vs BFS Cache Misses](charts/veb_vs_bfs_cache_misses.svg)

![Cache-Oblivious Matrix Transpose](charts/cache_oblivious_transpose.svg)
