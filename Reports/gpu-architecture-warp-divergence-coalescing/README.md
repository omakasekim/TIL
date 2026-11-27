# GPU Architecture: SIMT Warp Divergence & Global Memory Coalescing

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Modern GPUs execute threads in lockstep **warps** (32 lanes per warp on NVIDIA SIMT architectures) sharing a single instruction fetch unit and coalesced 128-byte L1/L2 memory transactions. Two microarchitectural pathologies dominate kernel performance:

1. **Control-Flow Warp Divergence:** When threads within the same 32-lane warp take different branches (`if/else` or `switch`), the Streaming Multiprocessor (SM) must execute each distinct path serially while masking off inactive lanes, dropping compute efficiency to $1 / P$ for $P$ divergent paths.
2. **Global Memory Coalescing:** When 32 lanes each load a 4-byte `float32` (128 bytes total), a contiguous **Structure-of-Arrays (SoA, stride-1)** layout hits a single 128-byte cache line (100% bus utilization). An **Array-of-Structures (AoS, stride-4)** layout triggers 4 transactions (25% utilization), and stride-32 or random gathers amplify memory traffic by up to **32×**.

```mermaid
flowchart LR
    Warp["32-Lane SIMT Warp"] --> Ctrl["Branch Unit\n(Active Lane Mask Stack)"]
    Ctrl -->|"1 Path -> 100% Eff\n8 Paths -> 12.5% Eff"| ALU["32 FP32 SIMT Lanes"]
    Warp --> Coal["Memory Coalescing Unit\n(128B Cache Lines)"]
    Coal -->|"SoA Stride-1 -> 1 Txn\nStride-32 -> 32 Txns"| DRAM["HBM / L2 Memory"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Simulates 32-lane warp branch masking across 1-, 2-, 4-, and 8-way divergence patterns, and models 128-byte cache-line coalescing across SoA stride-1, unaligned (+16B), AoS stride-4, stride-8, stride-32, and random gather patterns.
- [`test_poc.py`](test_poc.py): Verifies exact lane-efficiency degradation ($100\% \to 50\% \to 25\%$) and exact cache-line transaction counts (1 vs. 4 vs. 32).

```bash
uv run --python 3.12 python -W error Reports/gpu-architecture-warp-divergence-coalescing/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/gpu-architecture-warp-divergence-coalescing -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Warp Divergence Efficiency

| Branch Pattern | Distinct Paths | Warp Cycles | Active Lane Efficiency |
| :--- | ---: | ---: | ---: |
| Uniform (1 path) | 1 | 10 | **100.0%** |
| 2-Way (`lane < 16`) | 2 | 20 | 50.0% |
| Odd/Even (`lane % 2`) | 2 | 20 | 50.0% |
| 4-Way Switch (`lane % 4`) | 4 | 40 | 25.0% |
| 8-Way Switch (`lane % 8`) | 8 | 80 | 12.5% |

### 3.2 Global Memory Coalescing (32 Lanes × 4B = 128B Requested)

| Access Pattern | 128B Transactions | Bytes Fetched | Bus Utilization |
| :--- | ---: | ---: | ---: |
| **SoA Stride-1** | **1** | **128 B** | **100.0%** |
| Unaligned (+16B) | 2 | 256 B | 50.0% |
| AoS Stride-4 | 4 | 512 B | 25.0% |
| Stride-8 | 8 | 1,024 B | 12.5% |
| Random Gather | 29 | 3,712 B | 3.45% |
| Stride-32 | 32 | 4,096 B | 3.12% |

![Warp Divergence Efficiency](charts/warp_divergence_efficiency.svg)

![Memory Coalescing Efficiency](charts/memory_coalescing_efficiency.svg)
