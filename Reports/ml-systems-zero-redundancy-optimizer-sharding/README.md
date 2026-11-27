# ZeRO (Zero Redundancy Optimizer): Stages 1/2/3 & Data-Parallel Memory Sharding

> **Level:** PhD Year 3

## 1. Technical Overview

Standard Distributed Data Parallel (DDP) replicates the entire model state across all $N_d$ GPUs — for mixed-precision AdamW with $\Psi$ parameters, each GPU stores $2\Psi$ (FP16 parameters) $+ 2\Psi$ (FP16 gradients) $+ 12\Psi$ (FP32 master weights and Adam moments $m, v$) $= 16\Psi$ bytes. ZeRO eliminates this redundancy across three progressive sharding stages while remaining **numerically identical** to DDP:

- **ZeRO-1 (Optimizer State Sharding):** Partitions the $12\Psi$ FP32 optimizer states across $N_d$ GPUs ($4\Psi + 12\Psi/N_d$ per GPU) with the same $2\Psi$ communication volume as DDP.
- **ZeRO-2 (+ Gradient Sharding):** Replaces `AllReduce` with `ReduceScatter` so each GPU retains only its gradient shard ($2\Psi + 14\Psi/N_d$ per GPU), still at $2\Psi$ communication volume.
- **ZeRO-3 (+ Parameter Sharding):** Partitions FP16 parameters too ($16\Psi/N_d$ per GPU — linear memory scaling with $N_d$), performing on-the-fly `AllGather` during forward and backward passes at $3\Psi$ communication volume ($1.5\times$ DDP).

```mermaid
flowchart LR
    DDP["DDP: 16*Psi / GPU | 2*Psi Comm (AllReduce)"] --> Z1["ZeRO-1: 4*Psi + 12*Psi/N_d | 2*Psi Comm (Shard Opt)"]
    Z1 --> Z2["ZeRO-2: 2*Psi + 14*Psi/N_d | 2*Psi Comm (+ Shard Grads)"]
    Z2 --> Z3["ZeRO-3: 16*Psi/N_d | 3*Psi Comm (+ Shard Params via AllGather)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-systems-zero-redundancy-optimizer-sharding/poc.py
python3 -W error -m unittest discover -s Reports/ml-systems-zero-redundancy-optimizer-sharding -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Exact 4-GPU AdamW Equivalence & 7B LLM Mixed-Precision Memory Scaling (16 bytes/param)

Across 5 steps of simulated 4-GPU distributed AdamW (`n_params = 64`), DDP, ZeRO-1, ZeRO-2, and ZeRO-3 produce identical weights (`max_weight_diff = 0.0 < 1e-12`).

| Stage | Sim Peak Floats / GPU ($N_d=4$) | Comm Volume ($\Psi$) | 7B Mem @ 4 GPUs (GiB) | 7B Mem @ 8 GPUs (GiB) | 7B Mem @ 16 GPUs (GiB) | 7B Mem @ 64 GPUs (GiB) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `DDP` | `320` | `2.0x` | `104.31` | `104.31` | `104.31` | `104.31` |
| `ZeRO-1` | `176` | `2.0x` | `45.63` | `35.86` | `30.97` | `27.30` |
| `ZeRO-2` | `128` | `2.0x` | `35.86` | `24.45` | `18.74` | `14.46` |
| `ZeRO-3` | **`80`** | `3.0x` | **`26.08`** | **`13.04`** | **`6.52`** | **`1.63`** |

At $N_d = 64$ GPUs, ZeRO-3 achieves an exact **$64\times$** per-GPU state memory reduction (`104.31 GiB -> 1.63 GiB`) in exchange for $1.5\times$ communication volume (`3.0 Psi` vs. `2.0 Psi`).

![ZeRO 7B Memory Scaling](charts/zero_memory_scaling_7b.svg)

![ZeRO Memory vs Communication Tradeoff](charts/zero_comm_tradeoff.svg)
