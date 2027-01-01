# Selective State Space Models (Mamba / S6) & Work-Efficient Blelloch Parallel Scan

> **Level:** PhD Year 4

## 1. Technical Overview

Standard Transformer causal self-attention incurs $O(L^2 d)$ compute and $O(L)$ KV-cache memory per step, creating a severe bottleneck for long-context modeling. **Selective State Space Models (Mamba / S6)** achieve $O(L \cdot N)$ linear sequence complexity and $O(1)$ per-step inference state while retaining input-dependent selectivity via Zero-Order Hold (ZOH) discretization of $A$ (with Mamba's first-order step $\Delta_t B_t$ for $B$)—and unlock full GPU parallelism during training via an associative parallel prefix scan:

- **Input-Dependent Selective SSM (S6):** Computes step sizes $\Delta_t = \text{softplus}(w_\Delta x_t + b_\Delta)$, discretized state transition $\bar{A}_t = \exp(\Delta_t A)$, and input projection $\bar{B}_t = \Delta_t B_t(x_t)$ for the linear recurrence $h_t = \bar{A}_t h_{t-1} + \bar{B}_t x_t$, $y_t = C_t(x_t)^\top h_t$.
- **Work-Efficient Blelloch Parallel Prefix Scan:** Formulates the time-varying recurrence as an associative binary operator over affine maps $(a_2, b_2) \circ (a_1, b_1) = (a_2 a_1, a_2 b_1 + b_2)$. An up-sweep reduction tree plus down-sweep distribution tree evaluates all $L$ hidden states in exact $2 \log_2 L$ parallel circuit depth instead of $L$ sequential steps, matching the sequential recurrence to IEEE-754 machine precision ($< 10^{-16}$).
- **Linear vs. Quadratic Scaling:** Benchmarks Mamba ($N=8$) against standard Causal Self-Attention ($d=8$) across sequence lengths $L \in \{64, 128, 256, 512, 1024\}$.

```mermaid
flowchart LR
    A["Input Sequence x_1..x_L"] --> B["Selective ZOH Discretization (Delta_t, A_bar_t, B_bar_t)"]
    B --> C["Affine Semigroup Pairs (a_t, b_t)"]
    C --> D["Blelloch Up-Sweep Tree (log2 L)"]
    D --> E["Blelloch Down-Sweep Tree (log2 L)"]
    E --> F["Exact Hidden States h_1..h_L & Output y_t = C_t^T h_t"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-systems-state-space-mamba-parallel-scan/poc.py
python3 -W error -m unittest discover -s Reports/ml-systems-state-space-mamba-parallel-scan -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured with state dimension $N = 8$ and attention head dimension $d = 8$ across sequence lengths $L = 64$ to $1024$. The Mamba time covers a full forward pass: the discretization plus the sequential recurrence. The scan error is rounding noise, so its digits vary with the platform's math library:

| Sequence Length $L$ | Sequential Depth | Blelloch Parallel Depth | Max Scan Error | Mamba S6 (ms) | Causal Attention (ms) | Speedup vs. Attention |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| $L = 64$ | 64 | **12** | `2.78e-17` | **0.150** | 1.484 | **9.9x** |
| $L = 128$ | 128 | **14** | `2.78e-17` | **0.236** | 5.727 | **24.3x** |
| $L = 256$ | 256 | **16** | `2.78e-17` | **0.433** | 22.083 | **51.0x** |
| $L = 512$ | 512 | **18** | `5.55e-17` | **0.925** | 86.827 | **93.9x** |
| $L = 1024$ | 1024 | **20** | `8.33e-17` | **1.868** | 346.881 | **185.7x** |

At $L = 1024$, Blelloch parallel scan compresses the critical path by **51.2x** (from 1,024 sequential steps down to 20 parallel tree stages) with `8.33e-17` max absolute error, while Mamba's $O(L)$ scaling outperforms quadratic self-attention by **185.7x**. The depth is what a parallel machine would need; on one Python thread the scan does more arithmetic and runs about twice as slowly as the recurrence.

![Mamba vs Attention Scaling](charts/mamba_vs_attention_scaling.svg)

![Blelloch Scan Depth](charts/blelloch_scan_depth.svg)
