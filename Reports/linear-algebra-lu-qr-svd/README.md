# Numerical Linear Algebra: Partial-Pivoting LU, Gram-Schmidt QR & Jacobi SVD

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Matrix factorizations are the computational backbone of scientific computing, optimization, and machine learning. This module implements three core decompositions from scratch in pure Python: LU Decomposition with Partial Pivoting ($PA = LU$), Classical vs. Modified Gram-Schmidt QR factorization on ill-conditioned Hilbert matrices, and One-Sided Jacobi Singular Value Decomposition ($A = U \Sigma V^T$) with Eckart-Young low-rank approximation.

## Architecture

```mermaid
flowchart LR
    Mat["Dense Matrix A"] --> LU["Partial-Pivoting LU (PA = LU) -> Linear Solve"]
    Mat --> QR["CGS vs. MGS QR (A = QR) -> Orthogonality Stability"]
    Mat --> SVD["One-Sided Jacobi SVD (A = U Sigma V^T) -> Rank-k Approx"]
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Partial-Pivoting LU Solve (10x10 Dense System)

| Metric | Value |
|---|---:|
| $L_2$ Solution Residual $\|x - x_{\text{true}}\|_2$ | `3.2e-13` |

### QR Orthogonality Stability on Hilbert Matrices ($-\log_{10} \|Q^T Q - I\|_F$, higher is better)

| Hilbert Matrix | Modified Gram-Schmidt (digits) | Classical Gram-Schmidt (digits) |
|---|---:|---:|
| $H(4)$ | 12.37 | 10.29 |
| $H(6)$ | 9.51 | 7.12 |
| $H(8)$ | 6.26 | -0.15 |
| $H(10)$ | 3.89 | -0.54 |

### Jacobi SVD Rank-$k$ Relative Frobenius Error (12x8 Rank-3 + Noise Matrix)

| Rank $k$ | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Relative Error (%) | 70.12% | 32.42% | 6.85% | 4.50% | 3.20% | 1.76% | 1.14% | 0.00% |

## Visualizations

![QR Stability on Hilbert Matrices](charts/qr_orthogonality_stability.svg)

![Jacobi SVD Low-Rank Approximation Error](charts/svd_low_rank_error.svg)

## Key Takeaways

- **Modified Gram-Schmidt** re-orthogonalizes against updated vectors in-place, preserving `6.26` digits of orthogonality on $H(8)$ where Classical Gram-Schmidt completely loses orthogonality (`-0.15` digits).
- **Jacobi SVD** cleanly separates the 3 true signal singular values (`10.837, 9.450, 4.816`) from Gaussian noise (`<= 0.784`), reducing rank-3 reconstruction error to `6.85%`.

## Verification

```bash
python3 Reports/linear-algebra-lu-qr-svd/poc.py
python3 -m unittest discover -s Reports/linear-algebra-lu-qr-svd -p "test_*.py"
```
