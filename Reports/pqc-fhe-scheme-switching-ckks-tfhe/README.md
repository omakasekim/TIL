# FHE Scheme Switching: CKKS Packed Linear Algebra to TFHE Non-Linear LUT

> **Level:** PhD Year 4

## 1. Technical Overview

Modern privacy-preserving machine learning faces a fundamental FHE trade-off: **CKKS** excels at SIMD-packed linear algebra (matrix multiplications and convolutions) over approximate fixed-point numbers, whereas **TFHE** excels at exact non-linear activations (`ReLU`, `Sign`, `MaxPool`) via Programmable Bootstrapping (PBS) with zero multiplicative depth consumed. Scheme switching bridges both worlds inside a single encrypted pipeline:

- **CKKS RLWE Layer:** Encrypts packed real vectors over $R_q = \mathbb{Z}_q[X]/(X^N + 1)$ ($N = 32, q = 2^{30}, \Delta = 2^{16}$), supporting homomorphic addition and multiplication by plaintext constants (rescaling divides the modulus by the constant's scale, 256) with mean error $4.8 \times 10^{-5}$.
- **Sample Extraction & Modulus Switching:** Extracts each coefficient of the RLWE ciphertext into a scalar LWE ciphertext using the negacyclic extraction rule and modulus-switches from $q_{\text{CKKS}}$ ($2^{22}$ after the linear layer) down to the TFHE torus modulus $q_{\text{LWE}} = 2048$.
- **TFHE Programmable Bootstrapping (PBS) & Repacking:** Evaluates `ReLU(x) = max(0, x)` via a lookup table on a 2048-point torus (refreshing ciphertext noise at **0 CKKS multiplicative depth**), then repacks the refreshed LWE ciphertexts back into a packed CKKS RLWE ciphertext. **These two steps are modeled, not implemented:** the code computes the phase with the secret key, applies the function and encrypts again with fresh noise. That reproduces the precision of the real operations, not their cost or security.

```mermaid
flowchart LR
    A["Packed CKKS RLWE (q = 2^30)"] --> B["Homomorphic Linear Layer"]
    B --> C["SampleExtract + ModSwitch (q -> 2048)"]
    C --> D["TFHE Functional Bootstrapping (ReLU LUT)"]
    D --> E["Noise Refreshed (0 CKKS Depth)"]
    E --> F["Repack into CKKS RLWE"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-fhe-scheme-switching-ckks-tfhe/poc.py
python3 -W error -m unittest discover -s Reports/pqc-fhe-scheme-switching-ckks-tfhe -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured over 16 encrypted inputs spanning $[-1, 1]$ ($N = 32$, CKKS linear layer $y = 0.75x + 0.25x$ with MAE $4.8 \times 10^{-5}$). The Chebyshev rows evaluate the polynomial on the decrypted values:

| ReLU Evaluation Method | Mean Abs Error (MAE) | Max Error | CKKS Mult Depth Consumed | Model Run Time (ms) |
| :--- | ---: | ---: | ---: | ---: |
| `CKKS Cheb-d3` | 0.0323 | 0.0747 | 2 | 0.004 |
| `CKKS Cheb-d7` | 0.0089 | 0.0170 | 3 | 0.004 |
| `CKKS Cheb-d15` | 0.0016 | 0.0038 | 4 | 0.007 |
| **`CKKS->TFHE PBS`** | **0.0040** | **0.0131** | **0 (noise refreshed)** | 0.338 |

The run times are those of this model and say nothing about real CKKS or TFHE latency.

CKKS->TFHE scheme switching is more accurate than the degree-7 Chebyshev approximation (**0.0040** vs. **0.0089** MAE) and less accurate than degree 15 (**0.0016**), while consuming **0 CKKS multiplicative levels** (avoiding deep modulus chains and expensive CKKS bootstrapping on multi-layer networks).

![FHE ReLU Error Comparison](charts/fhe_relu_error_comparison.svg)

![FHE Multiplicative Depth Comparison](charts/fhe_mult_depth_comparison.svg)
