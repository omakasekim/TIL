# Columnar Storage & Vectorized Query Execution

> **Level:** Master's Year 1

## 1. Technical Overview

Analytical (OLAP) engines replace row-oriented tuple-at-a-time execution with **columnar layouts** and **vectorized batch processing**:

- **Volcano Tuple-at-a-Time vs. Vectorized Batches:** Classic Volcano iterators invoke a virtual `next()` function for every single tuple across every operator, causing severe instruction-cache pressure and branch mispredictions. Vectorized execution operates on tight contiguous column batches (`batch_size = 1024`), reducing operator dispatch overhead by **~700x** and enabling **late materialization** via selection vectors (reading `price` and `discount` only for rows that pass the `region_id` and `qty` filter).
- **Columnar Compression (Dictionary + RLE):** Storing homogeneous columns contiguously unlocks Run-Length Encoding (RLE) on sorted/clustered partition columns and compact dictionary codes on low-cardinality categorical attributes, shrinking footprint by **>7x**.

```mermaid
flowchart LR
    Col["Columnar Batches (1024 rows)"] --> Filt["Filter on region_id & qty"]
    Filt --> Sel["Selection Vector [i1, i2, ...]"]
    Sel -->|"Late Materialization"| Fetch["Fetch price & discount Only for Surviving Indices"]
    Fetch --> Agg["Vectorized SUM Aggregation"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/databases-columnar-vectorized-execution/poc.py
python3 -W error -m unittest discover -s Reports/databases-columnar-vectorized-execution -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Volcano vs. Vectorized Query Execution

| Table Size | Volcano Time (ms) | Vectorized Time (ms) | Speedup | Volcano Calls | Vectorized Calls |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 10,000 Rows | 0.430 | **0.180** | 2.39x | 20,691 | **30** |
| 25,000 Rows | 1.052 | **0.459** | 2.29x | 51,761 | **75** |
| 50,000 Rows | 2.108 | **0.836** | 2.52x | 103,411 | **147** |

![Vectorized Execution Speedup](charts/vectorized_exec_speedup.svg)

### 3.2 Storage Footprint (50,000 Analytical Rows)

| Storage Format | Size (KiB) | Compression Ratio vs. Row-Store |
| :--- | ---: | ---: |
| Row-Store | 2,148.44 | 1.00x |
| Columnar Raw | 1,757.81 | 1.22x |
| **Columnar (Dict + RLE)** | **293.19** | **7.33x** |

![Columnar Compression Footprint](charts/columnar_compression_footprint.svg)
