# Parallel Computing: Amdahl's Law, Gustafson's Law & MapReduce Combiners

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Scaling computation across $P$ processors is governed by two complementary analytical laws and one practical distributed-systems bottleneck (network shuffle):

1. **Amdahl's Law (Strong Scaling, Fixed Workload):** If a fraction $s$ of execution is inherently serial, speedup is bounded asymptotically by $1/s$:
   $$S_{\text{Amdahl}}(P) = \frac{1}{s + \frac{1 - s}{P}}$$
2. **Gustafson's Law (Weak Scaling, Fixed Wall-Clock Time):** When problem size scales proportionally with $P$, the parallel portion expands while serial setup stays constant:
   $$S_{\text{Gustafson}}(P) = P - s(P - 1)$$
3. **MapReduce Shuffle Optimization (Local Combiners):** In data-parallel frameworks, network shuffle is frequently the serial bottleneck. Pre-aggregating commutative/associative reductions (`sum`, `min`, `max`) locally on each map shard collapses Zipfian hot-key traffic before hash partitioning.

```mermaid
flowchart LR
    S["Input Shards (8x)"] --> Map["Map Phase (4,000 KV Emissions)"]
    Map --> Comb["Local Combiner (Per-Shard Pre-Aggregation)"]
    Comb -->|"448 KV Records (8.93x Reduction)"| Shuf["Hash Partition Shuffle (4 Reducers)"]
    Shuf --> Red["Reduce Phase (60 Unique Terms)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Evaluates Amdahl's Law ($s=5\%, 10\%$, and with a communication cost) and Gustafson's Law ($s=10\%$) across $P \in \{1, 2, 4, 8, 16, 32, 64\}$ cores, and runs a deterministic `MapReduceEngine` (Blake2b hash partitioning + sort + reduce) on an 8-shard Zipfian corpus with and without a local combiner.
- [`test_poc.py`](test_poc.py): Verifies Amdahl/Gustafson mathematical bounds, exact output equivalence between combiner and non-combiner runs, and >2× shuffle reduction.

```bash
uv run --python 3.12 python -W error Reports/parallel-computing-amdahl-gustafson-mapreduce/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/parallel-computing-amdahl-gustafson-mapreduce -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Analytical Parallel Speedup ($P = 1 \dots 64$)

| Cores ($P$) | Amdahl ($s=10\%$) | Amdahl ($s=10\%$) + Communication | Amdahl ($s=5\%$) | Gustafson ($s=10\%$) |
| :--- | ---: | ---: | ---: | ---: |
| 1 | 1.00× | 1.00× | 1.00× | 1.00× |
| 4 | 3.08× | 3.02× | 3.48× | 3.70× |
| 16 | 6.40× | **5.37×** | 9.14× | 14.50× |
| 64 | 8.77× | 4.17× | 15.42× | **57.70×** |

The communication column assumes that every extra core adds $c = 0.2\%$ of the serial run time for shuffle and barriers: $S(P) = 1 / (s + \frac{1 - s}{P} + c(P - 1))$. The speedup then peaks near $P = \sqrt{(1 - s)/c} \approx 21$ and falls afterwards.

### 3.2 MapReduce Shuffle Traffic (8 Shards, 4,000 Emissions, 4 Reducers)

| Execution Mode | Map Emitted | Shuffle Records | Max Reducer Load | Shuffle Reduction |
| :--- | ---: | ---: | ---: | ---: |
| Without Combiner | 4,000 | 4,000 | 1,484 | 1.00× |
| **With Local Combiner** | 4,000 | **448** | **148** | **8.93×** |

![Amdahl vs Gustafson Scaling](charts/amdahl_vs_gustafson.svg)

![MapReduce Combiner Shuffle Reduction](charts/mapreduce_combiner_shuffle.svg)
