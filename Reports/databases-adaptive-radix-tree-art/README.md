# Databases: Adaptive Radix Tree (ART) vs. Fixed-256 Trie

> **Level:** Master's Year 2

## 1. Technical Overview

Standard radix tries achieve $O(k)$ lookup latency independent of dataset size $N$, but allocating a fixed 256-pointer array (`2,064 B`) at every internal node causes catastrophic memory blowup on sparse 64-bit keys or long string keys.

The **Adaptive Radix Tree (ART)** resolves this space/speed dilemma with two complementary techniques:
1. **Adaptive Node Sizing:** Internal nodes dynamically grow and shrink across four compact layouts as fanout changes:
   - `Node4` (52 B): up to 4 sorted key bytes + 4 child pointers.
   - `Node16` (160 B): up to 16 keys searchable in a single SIMD compare.
   - `Node48` (656 B): 256-byte direct index array mapping to 48 child pointers.
   - `Node256` (2,064 B): direct 256-pointer array only when fanout exceeds 48.
2. **Path Compression:** Shared single-child byte chains are collapsed into a `prefix` buffer inside the internal node, cutting both tree height and node count on URL-like keys.

```mermaid
flowchart LR
    Insert["Insert Key Byte"] --> N4["Node4 (<=4 children, 52 B)"]
    N4 -->|"Grow (>4)"| N16["Node16 (<=16 children, 160 B)"]
    N16 -->|"Grow (>16)"| N48["Node48 (<=48 children, 656 B)"]
    N48 -->|"Grow (>48)"| N256["Node256 (<=256 children, 2,064 B)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a full `AdaptiveRadixTree` with dynamic `Node4`/`Node16`/`Node48`/`Node256` transitions and pessimistic path compression alongside a `FixedTrie256` baseline (keys must be prefix-free: fixed length or ending in a terminator byte), benchmarking 2,000 keys across Dense Sequential, Sparse 64-bit, and URL-Prefix workloads.
- [`test_poc.py`](test_poc.py): Verifies exact insert/lookup correctness, missing-key handling, automatic promotion to `Node256`, and `> 20×` memory reduction over `FixedTrie256` on URL prefixes.

```bash
uv run --python 3.12 python -W error Reports/databases-adaptive-radix-tree-art/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/databases-adaptive-radix-tree-art -v
```

---

## 3. Benchmark Results & Visual Analysis

### Memory Footprint & Lookup Depth (2,000 Keys / Workload)

| Workload | Fixed-256 Trie (B/key) | ART (B/key) | Memory Compression | ART Avg Lookup Hops |
| :--- | ---: | ---: | ---: | ---: |
| `Dense Seq` | 39.5 | 40.3 | 0.98× (parity) | 3.00 |
| `Sparse 64-bit` | 12,647.4 | **52.4** | **241.36×** | 3.02 |
| `URL Prefixes` | 4,788.7 | **111.4** | **42.99×** | 6.00 |

### ART Node Type Distribution (2,000 Sparse 64-bit Keys)

| Node Class | `Node4` | `Node16` | `Node48` | `Node256` |
| :--- | ---: | ---: | ---: | ---: |
| **Count** | 56 | 224 | 0 | 1 |

On sparse 64-bit keys, ART keeps 99.6% of internal nodes in compact `Node4`/`Node16` layouts, achieving **241.36×** memory savings over a fixed-256 trie while completing lookups in just **3.02 hops**.

![ART vs Fixed-256 Trie Memory](charts/art_vs_trie_memory.svg)

![ART Node Distribution](charts/art_node_distribution.svg)
