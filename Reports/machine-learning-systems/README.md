# Machine Learning Systems: Autograd, FlashAttention Tiling & INT8 Quantization

> **Level:** Master's Year 2

## 1. Technical Overview

Modern deep learning frameworks and LLM inference engines achieve orders-of-magnitude speedups not by changing mathematical semantics, but by co-designing numerical algorithms with hardware memory hierarchies:

1. **Reverse-Mode Automatic Differentiation (Autograd):** Builds a dynamic directed acyclic graph (DAG) of scalar/tensor operations during the forward pass, topologically sorts the graph, and propagates adjoints $\frac{\partial L}{\partial x}$ in reverse order in a single backward sweep.
2. **FlashAttention (Tiled Online Softmax):** Standard scaled dot-product attention materializes the full $N \times N$ attention score matrix in High-Bandwidth Memory (HBM), incurring $O(N^2)$ memory traffic. FlashAttention tiles $Q, K, V$ into $B_r \times B_c$ blocks inside on-chip SRAM and maintains running per-row maxima $m_i$ and rescaled normalizers $\ell_i$ (online softmax), achieving exact mathematical equivalence while reducing peak score memory to $O(B_r B_c)$.
3. **Symmetric AbsMax INT8 Quantization:** Maps FP32 weights $w$ onto 8-bit signed integers $q = \text{clip}(\text{round}(w / s), -127, 127)$ using scale $s = \max |w| / 127$, shrinking memory footprint by ~4× while preserving high Signal-to-Quantization-Noise Ratio (SQNR).

```mermaid
flowchart LR
    QKV["Q, K, V in HBM (N x d)"] --> Tile["Load Br x d and Bc x d Tiles into SRAM"]
    Tile --> Scores["Compute S_ij = Q_i K_j^T / sqrt(d)"]
    Scores --> Online["Online Softmax Update (m_new, l_new, rescale O_i)"]
    Online -->|"Next K,V Block"| Tile
    Online -->|"Final Normalize O_i / l_i"| Out["Write Output O to HBM (No N^2 Matrix)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a pure-Python reverse-mode autograd engine (`Value`) verified against central finite differences, exact tiled FlashAttention vs. materialized standard attention, and symmetric AbsMax INT8 quantization with SQNR measurement.
- [`test_poc.py`](test_poc.py): Verifies autograd accuracy (`< 1e-6` vs. numerical gradients), exact numerical equivalence between FlashAttention and standard attention (`< 1e-12` max error) with strictly lower peak memory, and INT8 compression (`> 3.9x`) with `> 35 dB` SQNR.

```bash
uv run --python 3.12 python -W error Reports/machine-learning-systems/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/machine-learning-systems -v
```

---

## 3. Benchmark Results & Visual Analysis

### Numerical Verification & INT8 Compression

| Component | Metric | Measured Result |
| :--- | :--- | ---: |
| Reverse-Mode Autograd | Max Gradient Error vs. Central Finite Diff | `~2e-10` (rounding noise, varies by platform) |
| FlashAttention ($N=32, d=8, B=8$) | Max Abs Numerical Diff vs. Standard Attention | `8.33e-17` |
| Symmetric INT8 Quantization (4,096 weights) | FP32 Footprint vs. INT8 Footprint | `16,384 B -> 4,100 B` (**4.00×**) |
| Symmetric INT8 Quantization (4,096 weights) | Signal-to-Quantization-Noise Ratio (SQNR) | **41.11 dB** |

### Peak Score Buffer Scaling (FP32, Tile $B = 64$)

| Sequence Length ($N$) | Standard Attention HBM (KiB) | FlashAttention SRAM Tile (KiB) | Memory Reduction |
| :--- | ---: | ---: | ---: |
| `N=128` | 64.0 | 16.0 | **4.0×** |
| `N=256` | 256.0 | 16.0 | **16.0×** |
| `N=512` | 1,024.0 | 16.0 | **64.0×** |
| `N=1024` | 4,096.0 | 16.0 | **256.0×** |
| `N=2048` | 16,384.0 | 16.0 | **1,024.0×** |

![FlashAttention Memory Scaling](charts/flash_attention_memory.svg)

![INT8 Quantization Footprint](charts/int8_quantization_footprint.svg)
