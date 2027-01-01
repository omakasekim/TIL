# Mixture-of-Experts (MoE): Sparse Top-k Routing, Capacity Factor & Load Balancing

> **Level:** PhD Year 3

## 1. Technical Overview

Sparse Mixture-of-Experts (MoE) layers decouple total parameter capacity from per-token FLOPs by routing each token $x_t$ to only the top-$k$ of $E$ experts ($k=1$ in Switch Transformer, $k=2$ in GShard):

- **Capacity Factor & Token Dropping:** Static accelerator shapes require fixed per-expert buffers of size $\text{cap} = \lceil \text{CF} \cdot T \cdot k / E \rceil$. Without load balancing, a "rich-get-richer" router collapses onto a few experts, overflowing their buffers and dropping a large fraction of tokens.
- **Switch Auxiliary Load-Balancing Loss:** To prevent routing collapse without breaking differentiability, the router minimizes
  $$\mathcal{L}_{\text{aux}} = E \sum_{i=1}^{E} f_i \cdot P_i$$
  where $f_i$ is the fraction of tokens dispatched to expert $i$ and $P_i = \frac{1}{T}\sum_{t=1}^{T} p_{t,i}$ is the mean router probability assigned to expert $i$. Uniform routing ($f_i = P_i = 1/E$) gives $\mathcal{L}_{\text{aux}} = 1.0$. That is the value to aim for, not a strict lower bound: the loss can dip below 1 when the experts chosen most often have a low mean probability.
- **Compute Efficiency:** With $E=8$ experts, Top-1 (Switch) activates only `12.5%` of FFN parameters (`1.0x` relative FLOPs) and Top-2 (GShard) activates `25.0%` (`2.0x`), versus `100.0%` (`8.0x`) for a parameter-matched Dense FFN.

```mermaid
flowchart LR
    X["Token Batch X (T=128)"] --> R["Router Logits Z = X*W_g + b -> Softmax P"]
    R --> TK["Top-k Sparse Dispatch (E=8 Experts)"]
    TK --> BF["Per-Expert Buffer cap = ceil(CF * T * k / E)"]
    BF -->|"Count <= cap"| EX["Expert FFN Compute"]
    BF -->|"Overflow"| DR["Token Dropped (Residual Skip)"]
    R --> AUX["Aux Loss L_aux = E * sum(f_i * P_i)"]
    AUX -->|"Gradient Update"| R
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-systems-moe-sparse-routing-load-balance/poc.py
python3 -W error -m unittest discover -s Reports/ml-systems-moe-sparse-routing-load-balance -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Collapsed vs. Aux-Balanced Router ($E=8$ Experts, $T=128$ Tokens, Top-1 Routing)

| Router State | Aux Loss ($\mathcal{L}_{\text{aux}}$) | Normalized Entropy | Drop Rate @ `CF=1.0` | Drop Rate @ `CF=1.25` | Drop Rate @ `CF=1.5` | Drop Rate @ `CF=2.0` | Expert Token Counts (`E0..E7`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `Collapsed` | `3.0648` | `0.4024` | `71.88%` | `65.62%` | `59.38%` | `46.88%` | `[69, 55, 2, 1, 0, 1, 0, 0]` |
| `Aux-Balanced` | **`1.0000`** | **`1.0000`** | **`0.00%`** | **`0.00%`** | **`0.00%`** | **`0.00%`** | `[16, 16, 16, 16, 16, 16, 16, 16]` |

The balanced router is measured on the same 128 tokens it was tuned on. On fresh tokens the split is less even.

### 3.2 Sparse vs. Dense Compute Scaling ($E=8$)

| Architecture | Active FFN Params (%) | Relative FFN FLOPs |
| :--- | ---: | ---: |
| `Dense FFN (8x)` | `100.0%` | `8.0x` |
| `MoE Top-2 (GShard)` | `25.0%` | `2.0x` |
| `MoE Top-1 (Switch)` | **`12.5%`** | **`1.0x`** |

![MoE Expert Load Balance](charts/moe_expert_load_balance.svg)

![MoE Capacity Factor Drop Rate](charts/moe_capacity_drop_rate.svg)
