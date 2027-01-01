# Probabilistic Data Structures: HyperLogLog (HLL) & Count-Min Sketch (CMS)

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

High-velocity telemetry streams (network flows, ad impressions, unique visitor counters) cannot afford exact hash tables (`O(N)` memory). Streaming systems trade exactness for sub-linear $O(1)$ space using two foundational sketches:

1. **HyperLogLog (HLL):** Hashes each item to 64 bits, uses the top $p$ bits to index $m = 2^p$ registers, and records the maximum leading-zero rank $\rho$ in the remaining $64 - p$ bits. Combining registers via a bias-corrected harmonic mean (plus **LinearCounting** for small cardinalities) estimates millions of distinct items within $\approx 1.04 / \sqrt{m}$ relative error using only **1–4 KB**.
2. **Count-Min Sketch (CMS) with Conservative Update:** Maintains a $d \times w$ counter matrix indexed by $d$ pairwise-independent hash functions, returning $\min_j C[j, h_j(x)]$ (never underestimating). **Conservative Update** increments only the minimum-valued counters on insertion, dramatically suppressing collision noise.

```mermaid
flowchart LR
    Stream["High-Velocity Event Stream"] --> HLL["HyperLogLog (m = 2^p regs)\nDistinct Cardinality in 1-4 KB"]
    Stream --> CMS["Count-Min Sketch (d x w)\nStandard vs. Conservative Update"]
    HLL --> Est1["Harmonic Mean + LinearCounting"]
    CMS --> Est2["Heavy-Hitter Frequency Estimate\n(Guaranteed >= True Count)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements `HyperLogLog` (Blake2b 64-bit hashing + LinearCounting correction) swept across $p \in \{6, 8, 10, 12\}$ on 25,000 distinct items, and `CountMinSketch` (standard vs. conservative update, `256 × 4`) on 12,000 Zipfian events.
- [`test_poc.py`](test_poc.py): Verifies `< 5%` HLL accuracy at $p=12$, CMS non-underestimation invariant, and conservative-update error reduction.

```bash
uv run --python 3.12 python -W error Reports/probabilistic-data-structures-hll-cms/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/probabilistic-data-structures-hll-cms -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 HyperLogLog Precision Sweep (25,000 Distinct Elements)

| Precision ($p$) | Registers ($m$) | Memory | Estimated Count | Measured Error | Theoretical RSE ($1.04/\sqrt{m}$) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `p=6` | 64 | 64 B | 24,768.4 | 0.93% | 13.00% |
| `p=8` | 256 | 256 B | 23,646.0 | 5.42% | 6.50% |
| `p=10` | 1,024 | 1 KB | 24,747.4 | 1.01% | 3.25% |
| **`p=12`** | **4,096** | **4 KB** | **25,063.2** | **0.25%** | **1.62%** |

### 3.2 Count-Min Sketch (12,000 Zipfian Events, `256 × 4` Sketch)

| Sketch Variant | Top-20 Heavy Hitters MAE | Mid/Tail Keys (500–549) MAE |
| :--- | ---: | ---: |
| Standard Count-Min Sketch | 7.35 | 7.92 |
| **Conservative Update CMS** | **0.00** | **4.78** |

Each HyperLogLog row is a single draw (one fixed hash function), so the measured errors do not fall steadily with $p$; the theoretical column is the typical error. In the sketch, Conservative Update removes the error on the heavy hitters and cuts the tail error by 1.7x.

![HyperLogLog Precision Error](charts/hll_precision_error.svg)

![Count-Min Sketch Conservative Update](charts/cms_conservative_update.svg)
