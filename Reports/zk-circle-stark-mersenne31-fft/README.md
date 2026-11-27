# Circle STARKs over Mersenne-31 ($p = 2^{31} - 1$): Circle Group & Circle FFT

> **Level:** PhD Year 4

## 1. Technical Overview

The Mersenne-31 prime $p = 2^{31} - 1$ offers hardware-friendly 31-bit modular arithmetic, but its multiplicative group $\mathbb{F}_p^*$ has order $p - 1 = 2 \cdot (2^{30} - 1)$ and lacks large power-of-two roots of unity required by standard Radix-2 NTTs. Circle STARKs resolve this by shifting from the multiplicative line to the unit circle:

- **Smooth Circle Group:** $C(\mathbb{F}_p) = \{(x, y) \in \mathbb{F}_p^2 : x^2 + y^2 = 1\}$ has order $p + 1 = 2^{31}$, providing exact power-of-two subgroups up to $2^{31}$ via the group law $(x_1, y_1) \cdot (x_2, y_2) = (x_1 x_2 - y_1 y_2,\; x_1 y_2 + y_1 x_2)$ and doubling map $\pi(x, y) = (2x^2 - 1, 2xy)$.
- **Twin-Coset Domains & Circle FFT:** On a standard coset $\text{shift} \cdot \langle G_n \rangle$ of size $N = 2^k$, conjugate pairs $(x_i, \pm y_i)$ split the polynomial into $f(x, y) = f_{\text{even}}(x) + y \cdot f_{\text{odd}}(x)$, after which the 2-to-1 projection $x \mapsto 2x^2 - 1$ recursively halves the domain in $O(N \log N)$ time.
- **Exact Inversion & Small-Field Throughput:** Inverse Circle FFT recovers coefficients bit-for-bit identically to naive $O(N^2)$ basis evaluation, while 31-bit Mersenne arithmetic outperforms 254-bit BN254 field arithmetic by nearly 3x even in pure Python.

```mermaid
flowchart LR
    A["M31 Field (p = 2^31 - 1)"] --> B["Circle Group C(F_p), |C| = 2^31"]
    B --> C["Twin-Coset Domain D_n (x, +/-y)"]
    C --> D["Fold by y: f_even(x) + y*f_odd(x)"]
    D --> E["Recursive x -> 2x^2 - 1 Butterflies O(N log N)"]
    E --> F["Exact Evaluations / Inverse CFFT"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-circle-stark-mersenne31-fft/poc.py
python3 -W error -m unittest discover -s Reports/zk-circle-stark-mersenne31-fft -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Circle FFT $O(N \log N)$ vs. Naive Evaluation $O(N^2)$ over $C(\mathbb{F}_{2^{31}-1})$

| Domain Size `N` | Circle FFT (ms) | Inverse CFFT (ms) | Naive Eval (ms) | CFFT Speedup |
| :--- | ---: | ---: | ---: | ---: |
| `16` | **0.027** | 0.128 | 0.100 | `3.65x` |
| `32` | **0.046** | 0.301 | 0.418 | `9.16x` |
| `64` | **0.104** | 0.684 | 1.853 | `17.75x` |
| `128` | **0.213** | 1.554 | 8.353 | `39.12x` |
| `256` | **0.503** | 3.684 | 35.339 | `70.26x` |
| `512` | **1.037** | 8.036 | 162.396 | **`156.63x`** |

### 3.2 Field Arithmetic Throughput (50,000 Multiply-Adds)

- **Mersenne-31 (31-bit):** **11.32 M ops/s**
- **BN254 Scalar (254-bit):** **3.85 M ops/s** (**2.94x** speedup for M31)

![Circle FFT Scaling](charts/circle_fft_scaling.svg)

![M31 vs BN254 Throughput](charts/m31_vs_bn254_throughput.svg)
