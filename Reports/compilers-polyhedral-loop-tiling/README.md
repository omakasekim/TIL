# Compilers: Polyhedral Loop Tiling & Cache Locality Optimization

> **Level:** Master's Year 2

## 1. Technical Overview

Polyhedral compilation represents affine loop nests as integer polyhedra and models data dependences as distance vectors $\vec{d} = (d_1, \dots, d_k)$. A loop nest is **fully permutable** (and therefore legally tileable along rectangular hyperplanes) if and only if every dependence distance vector is component-wise non-negative ($\vec{d} \ge \vec{0}$).

For dense matrix multiplication ($C_{ij} \mathrel{+}= A_{ik} B_{kj}$), the only loop-carried dependence is the reduction along $k$ with distance vector $(0, 0, 1) \ge \vec{0}$, proving that both loop interchange (`i-k-j`) and 3D polyhedral tiling (`ii-kk-jj-i-k-j`) are legally valid:
1. **Naive `i-j-k`:** Traverses $B$ column-wise (stride $N$), evicting cache lines before spatial reuse once a column of $B$ touches more lines than the cache holds.
2. **Loop Interchange (`i-k-j`):** Restores unit-stride spatial locality on $B$ and $C$, but once $N$ exceeds L1 capacity, rows of $B$ are evicted before temporal reuse.
3. **Polyhedral 3D Tiling (`B × B` blocks):** Keeps active $B \times B$ sub-matrices resident in L1 cache, reducing capacity misses by $O(B)$.

```mermaid
flowchart LR
    Loop["Affine Loop Nest (GEMM)"] --> Dep["Dependence Distance Check (d >= 0)"]
    Dep -->|"Legal"| Tile["Polyhedral 3D Tiling (ii, kk, jj, i, k, j)"]
    Dep -->|"Negative Component (e.g. 1,-1)"| Skew["Loop Skewing Required First"]
    Tile --> Cache["64B-Line LRU L1 Cache Simulator"]
    Cache --> Result["3.8x-5.6x Fewer L1 Misses & 0.0 Numerical Error"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a polyhedral dependence legality checker (`is_tiling_legal`), a 64-byte cache-line LRU L1 data cache simulator (`LRUCacheSim`, 4 KiB L1, 8 FP64 elements/line), and exact `gemm_ijk`, `gemm_ikj`, and `gemm_tiled` schedules across $N \in \{16, 24, 32, 48\}$ and tile sizes $B \in \{4, 8, 12, 16, 24, 48\}$.
- [`test_poc.py`](test_poc.py): Verifies polyhedral legality classification, exact numerical equivalence (`< 1e-11` error) between naive and tiled GEMM, and `> 3×` cache-miss reduction.

```bash
uv run --python 3.12 python -W error Reports/compilers-polyhedral-loop-tiling/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/compilers-polyhedral-loop-tiling -v
```

---

## 3. Benchmark Results & Visual Analysis

### L1 Cache Miss Scaling (4 KiB LRU Cache, Tile $B = 8$)

| Matrix Size ($N$) | Naive `i-j-k` Misses | Interchanged `i-k-j` Misses | Polyhedral Tiled ($B=8$) Misses | Miss Reduction (`i-j-k` / Tiled) |
| :--- | ---: | ---: | ---: | ---: |
| `N=16` | 96 | 96 | 128 | 0.75× (fits in L1) |
| `N=24` | 1,872 | 1,872 | **474** | **3.95×** |
| `N=32` | 4,352 | 4,352 | **1,152** | **3.78×** |
| `N=48` | 14,400 | 14,400 | **3,744** | **3.85×** |

The two untiled loops miss equally often here: the cache has 64 lines, and a column of $B$ touches at most 48, so `i-j-k` still gets its spatial reuse. In the same simulator they part at `N=57`, where `i-j-k` misses 190,473 times and `i-k-j` 24,013 times.

### Tile Size Sensitivity at $N = 48$ (Max Numerical Error: `0.0`)

| Tile Size ($B$) | `B=4` | `B=8` | `B=12` | `B=16` | `B=24` | `B=48` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **L1 Cache Misses** | 4,032 | 3,744 | 4,224 | **2,592** | 14,976 | 14,400 |

At $N = 48$, `B=16` achieves the cache sweet spot (**5.56×** fewer misses than untiled `B=48`), while `B=24` exceeds the 4 KiB L1 working-set budget and suffers a sharp capacity cliff.

![L1 Cache Misses Scaling](charts/loop_tiling_cache_misses.svg)

![Tile Size Sensitivity](charts/tile_size_sensitivity.svg)
