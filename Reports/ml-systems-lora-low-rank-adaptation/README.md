# ML Systems: LoRA (Low-Rank Adaptation) vs. Full Fine-Tuning

> **Level:** Master's Year 2

## 1. Technical Overview

Full fine-tuning of large foundation models requires storing FP32 weights, gradients, and first/second AdamW moments (`16 bytes/parameter`) for every weight matrix $W_0 \in \mathbb{R}^{d \times d}$. **Low-Rank Adaptation (LoRA)** exploits the empirical observation that task-specific weight updates $\Delta W$ reside in a low-dimensional intrinsic subspace:

$$h = W_0 x + \Delta W x = W_0 x + \frac{\alpha}{r} B A x, \qquad A \in \mathbb{R}^{d \times r},\; B \in \mathbb{R}^{r \times d},\; r \ll d.$$

1. **Frozen Base + Zero-Initialized Adapter:** $W_0$ is frozen; $A$ is Gaussian-initialized and $B$ is zero-initialized so $\Delta W = 0$ at step 0.
2. **Massive Optimizer State Compression:** Trainable parameters drop from $d^2$ to $2dr$—a $\frac{d}{2r}\times$ reduction (e.g., **256×** for $d=4096, r=8$).
3. **Zero Inference Latency Overhead:** After training, adapters fold directly into the base weights ($W_{\text{merged}} = W_0 + \frac{\alpha}{r} A B$) with bit-exact equivalence (`< 1e-14` floating-point error).

```mermaid
flowchart LR
    X["Input Activation x"] --> W0["Frozen Pretrained W0 (d x d)"]
    X --> A["Trainable A (d x r, Gaussian Init)"]
    A --> B["Trainable B (r x d, Zero Init)"]
    W0 --> Add["Sum: W0*x + (alpha/r)*B(Ax)"]
    B --> Add
    Add -->|"Post-Training Merge"| Merged["W_merged = W0 + (alpha/r)*AB (0 Inference Overhead)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements analytical gradient descent training for LoRA adapters from scratch (`train_lora_adapter`) on a synthetic adaptation task ($d=16$, intrinsic rank 4), verifies weight-merge numerical equivalence, and models trainable + AdamW optimizer state memory for a $4096 \times 4096$ Transformer projection layer across $r \in \{4, 8, 16, 32, 64\}$.
- [`test_poc.py`](test_poc.py): Verifies LoRA convergence (`> 85%` MSE reduction), exact merged-weight equivalence (`< 1e-12` max error), and `256×` optimizer-state memory savings at $r=8$.

```bash
uv run --python 3.12 python -W error Reports/ml-systems-lora-low-rank-adaptation/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/ml-systems-lora-low-rank-adaptation -v
```

---

## 3. Benchmark Results & Visual Analysis

### Rank Convergence (Frozen $W_0$ Baseline MSE = `0.99645`, Max Merge Error = `1.78e-15`)

| Adapter Rank ($r$) | Final Adaptation MSE | MSE Reduction vs. Frozen $W_0$ | Trainable Params ($d=16$) |
| :--- | ---: | ---: | ---: |
| `r=1` | 0.52283 | 47.53% | 12.5% |
| `r=2` | 0.19106 | 80.83% | 25.0% |
| `r=4` (Intrinsic Rank) | **0.04307** | **95.68%** | 50.0% |
| `r=8` | **0.00969** | **99.03%** | 100.0% |

### Trainable + AdamW State Memory ($4096 \times 4096$ Projection Layer)

| Configuration | Trainable Params | AdamW FP32 State (MiB) | Memory Reduction |
| :--- | ---: | ---: | ---: |
| Full Fine-Tuning | 16,777,216 | 256.0 MiB | 1.0× |
| **LoRA (`r=8`)** | **65,536** | **1.0 MiB** | **256.0×** |

![LoRA Parameter and Optimizer Memory](charts/lora_parameter_memory.svg)

![LoRA Rank Convergence](charts/lora_rank_convergence.svg)
