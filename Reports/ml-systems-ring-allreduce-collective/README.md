# Distributed ML Collective Communication: Ring AllReduce vs Tree vs PS

> **Level:** PhD Year 2

## 1. Technical Overview

Synchronizing gradients across $P$ GPUs in data-parallel deep learning is governed by the Hockney $\alpha$-$\beta$ communication model ($T = \text{steps} \cdot \alpha + \text{bytes} / \text{BW}$):

- **Parameter Server (PS):** A single root aggregates and broadcasts all gradients, scaling linearly in $P$ as $2(P - 1) M / \text{BW}$ and saturating the root NIC.
- **Ring AllReduce (Scatter-Reduce + AllGather):** Splits the gradient tensor into $P$ chunks. $P - 1$ Scatter-Reduce steps accumulate one reduced shard per rank, followed by $P - 1$ AllGather steps circulating final shards. Each GPU sends only $2 \frac{P-1}{P} M$ bytes—**bandwidth-optimal $O(1)$ per GPU** as $P$ grows, verified numerically to $< 10^{-15}$ max floating-point error.
- **Recursive Halving-Doubling (Tree) AllReduce:** Achieves the same bandwidth term $2\frac{P-1}{P} M / \text{BW}$ while reducing startup latency steps from $2(P - 1)$ to $2\log_2 P$, so it beats Ring by about 6x on small tensors ($\le 256\text{ KB}$). Ring closes in as tensors grow (19% slower at $64\text{ MB}$) but never overtakes in this model, which ignores link contention and $P$ that is not a power of two.

```mermaid
flowchart LR
    Grad["P GPU Ranks with Local Gradients (Size M)"] --> SR["Phase 1: Scatter-Reduce (P-1 Ring Steps, M/P per Step)"]
    SR --> Shard["Each Rank Holds 1 Fully Reduced Shard"]
    Shard --> AG["Phase 2: AllGather (P-1 Ring Steps, M/P per Step)"]
    AG --> Done["All P Ranks Hold Identical Global Gradient Sum"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-systems-ring-allreduce-collective/poc.py
python3 -W error -m unittest discover -s Reports/ml-systems-ring-allreduce-collective -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 64 MB Gradient AllReduce Scaling (100 GB/s Fabric, $\alpha = 5\,\mu\text{s}$)

| GPUs ($P$) | Parameter Server ($\mu\text{s}$) | Ring AllReduce ($\mu\text{s}$) | Tree AllReduce ($\mu\text{s}$) | Ring Speedup vs PS |
| :--- | ---: | ---: | ---: | ---: |
| 2 | 1352.2 | 681.1 | 681.1 | 1.99x |
| 4 | 4036.5 | 1036.6 | 1026.6 | 3.89x |
| 8 | 9405.2 | 1244.4 | 1204.4 | 7.56x |
| 16 | 20142.7 | 1408.3 | 1298.3 | 14.30x |
| 32 | 41617.5 | 1610.2 | 1350.2 | 25.85x |

### 3.2 Latency by Message Size ($P = 32$ GPUs)

| Tensor Size | Ring AllReduce ($\mu\text{s}$) | Tree AllReduce ($\mu\text{s}$) |
| :--- | ---: | ---: |
| 16 KB | 310.3 | 50.3 |
| 64 KB | 311.3 | 51.3 |
| 256 KB | 315.1 | 55.1 |
| 1 MB | 330.3 | 70.3 |
| 16 MB | 635.1 | 375.1 |
| 64 MB | 1610.2 | 1350.2 |

![AllReduce Bandwidth Scaling](charts/allreduce_bandwidth_scaling.svg)

![Ring vs Tree by Message Size](charts/allreduce_small_vs_large_msg.svg)
