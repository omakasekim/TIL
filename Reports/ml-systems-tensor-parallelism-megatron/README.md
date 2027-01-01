# Megatron-LM 1D Tensor Parallelism (Column & Row-Parallel MLP)

> **Level:** PhD Year 2

## 1. Technical Overview

**Megatron-LM** scales large Transformer layers across multiple GPUs within an NVLink node by partitioning weight matrices along complementary dimensions so that nonlinearities execute locally with minimal collectives:

- **Column-Parallel First Linear Layer ($W_1 = [W_{1,0} \mid \dots \mid W_{1,TP-1}]$):** Replicates input $X$ across ranks ($f$ is identity in forward, AllReduce on $\nabla X$ in backward). Each rank computes $Z_r = \text{GeLU}(X W_{1,r})$ with **zero** forward communication because $\text{GeLU}$ is elementwise.
- **Row-Parallel Second Linear Layer ($W_2 = [W_{2,0}; \dots; W_{2,TP-1}]$):** Each rank computes partial output $Y_r = Z_r W_{2,r}$ followed by a single AllReduce ($g$ is AllReduce in forward, identity in backward).
- **Exact Numerical Equivalence:** Forward output $Y$ and backward gradients $(\nabla X, \nabla W_1, \nabla W_2)$ match an unsharded single-GPU reference to about one rounding step ($< 10^{-16}$ max absolute error on the benchmark inputs) across $TP \in \{2, 4, 8\}$.

```mermaid
flowchart LR
    X["Input Activation X (Replicated)"] -->|"f (Fwd: Id / Bwd: AllReduce)"| W1["Column-Parallel W1_r [H, 4H/TP]"]
    W1 --> GeLU["Local GeLU(X @ W1_r) (0 Comm)"]
    GeLU --> W2["Row-Parallel W2_r [4H/TP, H]"]
    W2 -->|"g (Fwd: AllReduce / Bwd: Id)"| Y["Output Y = sum_r Y_r"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-systems-tensor-parallelism-megatron/poc.py
python3 -W error -m unittest discover -s Reports/ml-systems-tensor-parallelism-megatron -v
```

---

## 3. Benchmark Results & Visual Analysis

The times and volumes below come from an analytical model (FLOPs over peak TFLOPS, ring AllReduce bytes over link bandwidth), not from a GPU run.

### 3.1 Transformer Layer Scaling ($H = 4096$, $B \cdot S = 2048$, FP16, 312 TFLOPS, 300 GB/s NVLink)

| Tensor Parallel ($TP$) | Weights / GPU (MB) | Compute / Layer (ms) | AllReduce Comm (ms) | AllReduce Volume (MB) | Comm Overhead |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 1 | 384.0 | 7.929 | 0.000 | 0.0 | 0.00% |
| 2 | 192.0 | 3.965 | 0.224 | 64.0 | 5.34% |
| 4 | 96.0 | 1.982 | 0.336 | 96.0 | 14.48% |
| 8 | 48.0 | 0.991 | 0.391 | 112.0 | 28.31% |

![Megatron TP Memory Scaling](charts/megatron_tp_memory_scaling.svg)

![Megatron TP Compute vs Comm](charts/megatron_tp_comm_vs_compute.svg)
