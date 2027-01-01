# Streaming Algorithms: Reservoir Sampling, Misra-Gries & Count-Min Sketch

> **Level:** Master's Year 1

## 1. Technical Overview

Single-pass sublinear-space streaming algorithms summarize massive high-velocity data streams without storing all distinct keys:

- **Reservoir Sampling (Vitter's Algorithm R):** Maintains a uniformly random sample of size `k` in `O(k)` memory without knowing stream length `N` in advance—each element `i > k` replaces a random slot with probability `k / i`.
- **Misra-Gries Heavy Hitters:** Maintains at most `k - 1` counters in deterministic `O(k)` space. Guarantees every element with true count `> N / k` is retained with one-sided underestimation error bounded by `N / k`.
- **Count-Min Sketch (`d × w` Hash Array):** Uses `d` pairwise-independent hash functions over width `w` buckets. Taking the minimum across all `d` rows provides a one-sided overestimate with high probability in `O((1/ε) log(1/δ))` space.

```mermaid
flowchart LR
    Stream["Zipfian Data Stream (40,000 Events)"] --> Res["Reservoir Sampler O(k): Uniform Sample"]
    Stream --> MG["Misra-Gries O(k): Deterministic Heavy Hitters"]
    Stream --> CMS["Count-Min Sketch O(d·w): Probabilistic Frequency"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/algorithms-streaming-reservoir-misra-gries/poc.py
python3 -W error -m unittest discover -s Reports/algorithms-streaming-reservoir-misra-gries -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Top-5 Heavy-Hitter Mean Relative Error (%) on 40,000-Event Zipfian Stream

| Algorithm | Compact Budget Error | Generous Budget Error | Error Direction |
| :--- | ---: | ---: | :--- |
| Misra-Gries (`k = 64` / `256`) | 14.54% | 2.26% | Underestimate (`≤ N/k`) |
| **Count-Min Sketch (`128×4` / `512×4`)** | **2.02%** | **0.25%** | Overestimate (Hash Collisions) |

![Streaming Heavy Hitter Error](charts/streaming_heavy_hitter_error.svg)

### 3.2 Memory Footprint Comparison (2,247 Distinct Observed Keys)

| Data Structure | Memory Footprint (KiB) | Reduction vs. Exact |
| :--- | ---: | ---: |
| Exact HashMap | 140.44 | 1.0x |
| Count-Min Sketch (`512×4`) | 8.00 | **17.6x** |
| Misra-Gries (`k = 256`) | 6.00 | **23.4x** |
| **Reservoir Sampler (`k = 500`)** | **3.91** | **35.9x** |

Sizes are worked out from an assumed cost per entry (64 B per dict entry, 4 B per sketch cell, 24 B per Misra-Gries counter, 8 B per sample), not measured.

![Streaming Memory Footprint](charts/streaming_memory_footprint.svg)
