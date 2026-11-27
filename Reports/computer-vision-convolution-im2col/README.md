# Computer Vision: Direct 2D Convolution vs. `im2col` GEMM vs. Separable 1D Factorization

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

2D spatial convolution is the primary compute kernel in classical image processing and Convolutional Neural Networks (CNNs). Three algorithmic formulations trade off memory footprint, BLAS vectorization, and asymptotic arithmetic intensity:

1. **Direct 2D Convolution:** Slides a $K \times K$ kernel across an $H \times W$ image in nested loops, performing $O(H W K^2)$ multiply-accumulates (MACs) with zero extra memory.
2. **`im2col` + GEMM:** Unrolls every $K \times K$ receptive field into a row of an $(H_{\text{out}} W_{\text{out}}) \times K^2$ patch matrix so convolution reduces to a single dense matrix multiplication (GEMM), enabling hardware Tensor Core / SIMD BLAS acceleration at the cost of $K^2\times$ memory expansion.
3. **Separable 1D Convolution:** For rank-1 kernels $K = v \cdot h^T$ (such as Gaussian blur and Sobel edge detectors), factoring into a horizontal 1D pass followed by a vertical 1D pass cuts MACs from $O(K^2)$ to $O(2K)$ per pixel.

```mermaid
flowchart LR
    Img["Input Image (48x48)"] --> Dir["Direct 2D Sliding Window\nO(H*W*K^2) MACs"]
    Img --> Im2["im2col Patch Matrix -> GEMM\nBLAS/SIMD Friendly"]
    Img --> Sep["Separable 1D Pass (H then V)\nO(H*W*2K) MACs"]
    Dir --> Ver["Exact Numerical Verification\n(max |diff| < 1e-9)"]
    Im2 --> Ver
    Sep --> Ver
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements `conv2d_direct`, `conv2d_im2col_gemm`, and `conv2d_separable` on a 48×48 floating-point image across Gaussian kernels $K \in \{3, 5, 7, 9\}$, asserting `< 1e-9` max absolute error between all three outputs.
- [`test_poc.py`](test_poc.py): Verifies exact numerical equivalence across all three implementations and strict MAC reduction for separable convolution.

```bash
uv run --python 3.12 python -W error Reports/computer-vision-convolution-im2col/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/computer-vision-convolution-im2col -v
```

---

## 3. Benchmark Results & Visual Analysis

| Kernel Size | Direct / `im2col` (KMACs) | Separable 1D (KMACs) | MAC Reduction | Direct (ms) | `im2col` (ms) | Separable (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `3×3` | 19.0 | **13.0** | 1.47× | 0.67 | 1.32 | **0.43** |
| `5×5` | 48.4 | **20.2** | 2.39× | 1.29 | 2.13 | **0.51** |
| `7×7` | 86.4 | **26.5** | 3.27× | 1.96 | 3.19 | **0.63** |
| `9×9` | 129.6 | **31.7** | **4.09×** | 2.75 | 4.62 | **0.68** |

In pure Python (without native BLAS), `im2col` pays patch-copy overhead while Separable 1D achieves a **4.09× MAC reduction** and **4.0× wall-clock speedup** at $K = 9$.

![2D Convolution MACs Comparison](charts/conv2d_macs_comparison.svg)

![2D Convolution Runtime Scaling](charts/conv2d_runtime_scaling.svg)
