# Homomorphic Encryption: BFV-Style Ring-LWE Scheme & Multiplicative Noise Budget

> **Level:** PhD Year 1

## 1. Technical Overview

The **Brakerski/Fan-Vercauteren (BFV)** scheme is a scale-invariant Ring-LWE Somewhat Homomorphic Encryption (SHE) scheme over $R_q = \mathbb{Z}_q[x]/(x^n + 1)$ with plaintext modulus $t \ll q$ and scaling factor $\Delta = \lfloor q/t \rfloor$:

- **Encryption & Decryption:** A message $m \in R_t$ is scaled into the most significant bits of $c_0 = \text{pk}_0 \cdot u + e_1 + \Delta m$, while noise lives in the least significant bits. Decryption computes $\lfloor \frac{t}{q} (c_0 + c_1 \cdot s) \rceil \bmod t$, succeeding as long as the invariant noise $\|v\|_\infty < \frac{q}{2t}$.
- **Homomorphic Multiplication & Relinearization:** Multiplying two degree-1 ciphertexts produces a degree-2 ciphertext $(d_0, d_1, d_2)$ scaled by $\lfloor \frac{t}{q} d_i \rceil$, which is reduced back to degree 1 via base-$w$ gadget decomposition and the relinearization key `rlk` encrypting $w^i s^2$.
- **Noise Budget:** Remaining noise budget is $\log_2(q / (2 t \|v\|_\infty))$ bits. Homomorphic additions consume $<1.4$ bits over 4 operations, whereas each multiplication consumes $\sim 6\text{--}8$ bits; decryption fails once the budget reaches 0.

```mermaid
flowchart LR
    CT1["Ciphertext ct1 (c0, c1)"] --> Mul["Tensor Product + Rescale round(t/q * d_i)"]
    CT2["Ciphertext ct2 (c0', c1')"] --> Mul
    Mul --> Deg2["Degree-2 Ciphertext (c0, c1, c2)"]
    Deg2 --> Relin["Base-w Relinearization with rlk(s^2)"]
    Relin --> Out["Degree-1 Ciphertext (Noise Budget -= ~7 bits)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/homomorphic-encryption-bfv-noise-budget/poc.py
python3 -W error -m unittest discover -s Reports/homomorphic-encryption-bfv-noise-budget -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Remaining Noise Budget (bits) vs. Multiplicative Depth (`n = 16, t = 17`)

| Ciphertext Modulus | Depth 0 | Depth 1 | Depth 2 | Depth 3 | Depth 4 | Max Exact Depth |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| `q = 2^24` | 14.66 | 6.93 | 0.72 | 0.00 (Fail) | 0.00 (Fail) | **2** |
| `q = 2^32` | 22.59 | 15.85 | 9.98 | 3.88 | 0.00 (Fail) | **3** |
| `q = 2^40` | 31.11 | 22.78 | 17.23 | 10.77 | **4.19** | **4+** |

### 3.2 Noise Consumed: Homomorphic Addition vs. Multiplication (`q = 2^32`)

| Operation Count | Homomorphic Add (bits consumed) | Homomorphic Mul + Relin (bits consumed) |
| :--- | ---: | ---: |
| 1 op | **0.79** | 8.76 |
| 2 ops | **1.00** | 14.27 |
| 3 ops | **0.79** | 20.51 |
| 4 ops | **1.35** | 23.45 (all of it) |

![BFV Noise Budget vs Depth](charts/bfv_noise_budget_depth.svg)

![BFV Add vs Mul Noise Consumption](charts/bfv_add_vs_mul_noise.svg)
