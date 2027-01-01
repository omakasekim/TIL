# Distributed Mixture-of-Experts (MoE): Expert Parallelism & All-to-All Routing

> **Level:** PhD Year 5

## 1. Technical Overview

Sparse **Mixture-of-Experts (MoE)** layers decouple model parameter count from per-token FLOPs by routing each token to only the top-$k$ experts (here $k = 2$ out of $E = 8$ experts across $P = 8$ GPUs). In **Expert Parallelism (EP)**, routing imbalance directly creates distributed stragglers:

- **All-to-All Dispatch & Combine:** Tokens are scattered across GPUs to their assigned experts via an `All-to-All` collective, processed in parallel GEMMs, and gathered back via a second `All-to-All`.
- **Straggler Bottleneck & Auxiliary Load-Balancing Loss:** Without regularization, gating networks collapse onto popular experts; the most heavily loaded GPU dictates synchronous step latency. Adding the Switch/GShard auxiliary loss $\mathcal{L}_{\text{aux}} = E \sum_{i=1}^E f_i P_i$ drives routing toward uniform load ($\mathcal{L}_{\text{aux}} \to 1.0$).
- **Capacity Factor (CF) Overflow:** Bounding each expert's buffer to $\lceil \text{CF} \cdot \frac{k \cdot T}{E} \rceil$ caps worst-case memory and straggler compute, trading overflow token drops against compute efficiency.

```mermaid
flowchart LR
    TOK["4,096 Input Tokens Across 8 GPUs"] --> GATE["Top-2 Gating Router + Aux Load-Balance Loss"]
    GATE --> A2A1["All-to-All Dispatch Collective"]
    A2A1 --> EXP["Parallel Expert GEMMs (Capacity Factor Clamping)"]
    EXP --> A2A2["All-to-All Combine Collective"]
    A2A2 --> OUT["Residual Output (Latency Governed by Max-Loaded GPU)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-systems-distributed-moe-expert-parallelism/poc.py
python3 -W error -m unittest discover -s Reports/ml-systems-distributed-moe-expert-parallelism -v
```

---

## 3. Benchmark Results & Visual Analysis

This is a simulation with a cost model (`1.4 us` per token on an expert, `180 us` plus `0.22 us` per token for each All-to-All). No router is trained: the aux-balanced rows assume that training with $\mathcal{L}_{\text{aux}}$ shrinks the router's bias by 85%.

Imbalance and $\mathcal{L}_{\text{aux}}$ describe what the router asks for, before the capacity limit. With top-2 of 8 experts the worst possible imbalance is `4x`. The step times include the limit, here `CF = 3.0`, which is why the unbalanced step stays at about `5.05 ms`.

### 3.1 Straggler Load Imbalance & Step Latency vs. Routing Skew ($T = 4,096$, Top-2, $E = 8$)

| Routing Skew ($\alpha$) | Unbalanced Imbalance | Aux-Balanced Imbalance | Unbalanced Step (ms) | Aux-Balanced Step (ms) | Unbalanced $\mathcal{L}_{\text{aux}}$ | Aux-Balanced $\mathcal{L}_{\text{aux}}$ |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `0.0` | `1.048x` | `1.048x` | `2.256` | `2.256` | `1.000` | `1.000` |
| `0.5` | `3.298x` | `1.374x` | `5.054` | `2.724` | `1.606` | `1.012` |
| `1.0` | `3.970x` | `1.720x` | `5.054` | `3.219` | `2.799` | `1.048` |
| `1.5` | `3.999x` | `2.095x` | `5.056` | `3.756` | `3.550` | `1.113` |

### 3.2 Token Drop Rate (%) vs. Expert Capacity Factor ($\alpha = 1.2$)

| Capacity Factor (CF) | Unbalanced Drop Rate (%) | Aux-Balanced Drop Rate (%) | Aux-Balanced Step (ms) |
| :--- | ---: | ---: | ---: |
| `1.00` | `57.12%` | `13.00%` | `2.190` |
| `1.25` | `50.87%` | `7.95%` | `2.548` |
| `1.50` | `44.62%` | `4.82%` | `2.907` |
| `2.00` | `32.12%` | `0.00%` | `3.460` |

- **Straggler & Drop Mitigation:** At $\alpha = 0.5$, auxiliary load balancing reduces step latency by `1.86x` (`5.054 ms` down to `2.724 ms`), and at `CF = 1.25` ($\alpha = 1.2$) it cuts dropped tokens by `6.4x` (`50.87%` down to `7.95%`), reaching `0.00%` drops at `CF = 2.0`.

![MoE Straggler Latency vs Skew](charts/moe_straggler_latency.svg)

![MoE Token Drop Rate vs Capacity Factor](charts/moe_capacity_drop_rate.svg)
