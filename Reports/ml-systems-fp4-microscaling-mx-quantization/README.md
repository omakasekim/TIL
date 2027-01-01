# Microscaling (MX) FP4 & FP6 Block-Floating-Point Quantization

> **Level:** PhD Year 5

## 1. Technical Overview

Large Language Model activations exhibit heavy-tailed **outlier channels** ($4\times$ to $16\times$ larger than typical features) that destroy uniform per-tensor INT4 quantization precision. **OCP Microscaling (MX)** formats solve this with fine-grained hardware block floating point:

- **Shared E8M0 Power-of-Two Scale ($k = 32$):** Every contiguous block of 32 elements shares a single 8-bit exponent-only (`E8M0`) scale factor, confining outlier dynamic range to a 32-element tile at an amortized overhead of only `0.25 bits/param`.
- **MXFP4 (`E2M1`, `4.25` bpp) & MXFP6 (`E2M3`, `6.25` bpp):** Non-uniform floating-point element encodings allocate higher resolution near zero while preserving wide dynamic range, delivering `3.76x` (MXFP4) and `2.56x` (MXFP6) memory compression over FP16.
- **Hardware-Friendly Dot Products:** Because `E8M0` scales are pure powers of two, inner-product accumulation shifts exponents without floating-point multiplier overhead on scale factors.

```mermaid
flowchart LR
    TENS["FP32 Activation / Weight Tensor (Heavy-Tail Outliers)"] --> BLK["Partition into k=32 Micro-Blocks"]
    BLK --> SCALE["Extract Shared Power-of-Two E8M0 Scale per Block"]
    SCALE --> Q4["MXFP4 (E2M1, 4.25 bpp, 3.76x Compression)"]
    SCALE --> Q6["MXFP6 (E2M3, 6.25 bpp, 2.56x Compression)"]
    Q4 --> GEMM["Block-Scaled Matrix Multiply (FP32 Accumulate)"]
    Q6 --> GEMM
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-systems-fp4-microscaling-mx-quantization/poc.py
python3 -W error -m unittest discover -s Reports/ml-systems-fp4-microscaling-mx-quantization -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Elementwise SQNR (dB) Across Activation Outlier Magnitudes ($N = 2,048$, 2% Outlier Channels)

| Outlier Magnitude | INT4 Per-Tensor (dB) | INT4 Group-32 (dB) | MXFP4 (dB) | MXFP6 (dB) |
| :--- | ---: | ---: | ---: | ---: |
| `1x` | `16.33` | `20.12` | `19.00` | `31.05` |
| `4x` | `9.60` | `18.13` | `18.15` | `30.32` |
| `8x` | `6.03` | `15.44` | `16.55` | `28.44` |
| `16x` | `7.23` | `14.20` | `15.03` | `27.08` |

### 3.2 Quantized GEMM Relative Frobenius Error & Memory Footprint (`16x128 @ 128x16`)

| Format | Effective Bits / Param | Compression vs. FP16 | Normal Dist Error (%) | 12x Outlier Error (%) |
| :--- | ---: | ---: | ---: | ---: |
| `INT4-PerTensor` | `4.00` | `4.00x` | `13.70%` | `29.70%` |
| `INT4-Group32` | `4.50` | `3.56x` | `12.45%` | `18.07%` |
| `MXFP4` | `4.25` | `3.76x` | `13.53%` | `20.41%` |
| `MXFP6` | `6.25` | `2.56x` | `3.21%` | `3.90%` |

- **Outlier Resilience:** At `16x` outlier magnitude, `MXFP4` maintains `15.03 dB` SQNR (`+7.80 dB` over per-tensor INT4 and `+0.83 dB` over INT4 Group-32 at lower bit width), while `MXFP6` achieves `27.08 dB` SQNR and only `3.90%` GEMM error under `12x` outliers.
- **Where MXFP4 does not win:** In the matrix product, where both operands are quantized, INT4 Group-32 has the lower error at 4 bits (`12.45%` vs. `13.53%` on normal data, `18.07%` vs. `20.41%` with outliers), and it has the better SQNR without outliers (`20.12` vs. `19.00 dB`). MXFP4 spends `0.25` bits per value less.

![Microscaling SQNR vs Outliers](charts/mx_sqnr_outliers.svg)

![Quantized GEMM Error Comparison](charts/mx_gemm_error_and_bpp.svg)
