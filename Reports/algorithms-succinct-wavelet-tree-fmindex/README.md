# Algorithms: Succinct Data Structures — Wavelet Tree & FM-Index

> **Level:** Master's Year 2

## 1. Technical Overview

Uncompressed full-text indexes such as Suffix Arrays require $4\text{–}8$ bytes per character on top of the original text—prohibitive for multi-gigabase genomes. The **FM-Index** (Ferragina & Manzini) combines the **Burrows-Wheeler Transform (BWT)** with a **Wavelet Tree** to achieve both compressed space ($O(N \log |\Sigma|)$ bits, often smaller than the raw ASCII text itself) and exact substring counting in $O(|P| \log |\Sigma|)$ time independent of text length $N$:

1. **Burrows-Wheeler Transform (BWT):** Sorts all cyclic rotations of text $T\$$ via a prefix-doubling Suffix Array and emits the last column `L[i] = T[(SA[i] - 1) mod N]`.
2. **Wavelet Tree:** Recursively partitions the alphabet $\Sigma$ into left/right halves using succinct rank-enabled bitvectors (`rank0`/`rank1` in $O(1)$), answering arbitrary `rank(c, i)` queries in $O(\log |\Sigma|)$ bit operations.
3. **LF-Mapping Backward Search:** For each character $c$ of pattern $P$ from right to left, updates the suffix-array interval $[lo, hi) \leftarrow [C[c] + \text{rank}(c, lo),\; C[c] + \text{rank}(c, hi))$.

```mermaid
flowchart LR
    Text["DNA Text T$"] --> SA["Prefix-Doubling Suffix Array"]
    SA --> BWT["BWT Column L + C-Table"]
    BWT --> WT["Balanced Wavelet Tree (Rank Bitvectors)"]
    Pat["Query Pattern P (Reverse)"] --> Back["Backward Search: lo/hi = C[c] + WT.rank(c, lo/hi)"]
    WT --> Back
    Back --> Cnt["Exact Match Count = hi - lo in O(|P| log |Sigma|)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements `RankBitvector`, balanced `WaveletNode`, prefix-doubling Suffix Array construction, and `FMIndex` backward search. Verifies 100% exact count equivalence against naive substring matching across DNA strings of lengths $N \in \{512, 1024, 2048, 4096, 8192\}$ and benchmarks space compression vs. an uncompressed 32-bit Suffix Array + Text.
- [`test_poc.py`](test_poc.py): Verifies exact `count()` on classic strings (`banana`) and random 1,024-bp DNA sequences, and confirms `> 8×` space reduction over uncompressed Suffix Array + Text.

```bash
uv run --python 3.12 python -W error Reports/algorithms-succinct-wavelet-tree-fmindex/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/algorithms-succinct-wavelet-tree-fmindex -v
```

---

## 3. Benchmark Results & Visual Analysis

| DNA Length ($N$) | Text + 32b SA (B) | Succinct FM-Index (B) | Space Compression | Linear Scan Ops | FM-Index Rank Ops (8-mer) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `N=512` | 2,560 | **246** | **10.41×** | 512 | **41.6** |
| `N=1024` | 5,120 | **443** | **11.56×** | 1,024 | **41.6** |
| `N=2048` | 10,240 | **838** | **12.22×** | 2,048 | **41.2** |
| `N=4096` | 20,480 | **1,644** | **12.46×** | 4,096 | **39.4** |
| `N=8192` | 40,960 | **3,246** | **12.62×** | 8,192 | **39.9** |

At $N = 8,192$, the Wavelet-Tree FM-Index compresses the full-text index by **12.62×** (`3.2 KiB` vs. `40.0 KiB`) while answering exact 8-mer count queries in **~40 bitvector rank operations**—independent of text size $N$ (39.4 to 41.6 across the table). The FM-Index sizes are computed for a packed layout at 1.25 bits per bitvector entry; the Python lists in `poc.py` take more.

![FM-Index Memory Footprint](charts/fmindex_memory_footprint.svg)

![FM-Index Query Scaling](charts/fmindex_query_scaling.svg)
