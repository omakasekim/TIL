# TFHE Functional Bootstrapping & Blind Rotation

> **Level:** PhD Year 3

## 1. Technical Overview

TFHE (Fast Fully Homomorphic Encryption over the Torus) achieves **unbounded homomorphic circuit depth** by refreshing noisy LWE ciphertexts after every gate via **Programmable/Functional Bootstrapping**:

- **LWE Phase-to-Exponent Mapping:** An LWE ciphertext $(a, b) \in \mathbb{Z}_q^n \times \mathbb{Z}_q$ with $q = 2N$ maps its decryption phase $\varphi = b - \langle a, s \rangle \bmod 2N$ directly onto the negacyclic monomial $X^{-\varphi} \bmod (X^N + 1)$.
- **Blind Rotation via CMux & RGSW External Product:** Starting from a trivial RLWE accumulator holding a rotated Look-Up Table test polynomial $X^{-b} \cdot T(X)$, the evaluator iterates over each secret key bit encrypted as an RGSW bootstrapping key $\text{BK}_i = \text{RGSW}(s_i)$ and applies $\text{ACC} \leftarrow \text{CMux}(\text{BK}_i, \text{ACC}, X^{a_i}\text{ACC})$ using gadget-decomposed external products $\text{RLWE} \boxdot \text{RGSW}$.
- **Sample Extraction & Noise Reset:** Extracting the constant term of $X^{-\varphi} \cdot T(X)$ yields a refreshed LWE ciphertext whose noise is reset to a small constant ($\approx 0.21$ in $\mathbb{Z}_{64}$ units), completely independent of input noise.

```mermaid
flowchart LR
    LWE["Noisy LWE (a, b) mod 2N"] --> INIT["Init ACC = (0, X^{-b} * T(X))"]
    INIT --> BR["Blind Rotation Loop: ACC = CMux(RGSW(s_i), ACC, X^{a_i} ACC)"]
    BR --> SE["SampleExtract(coeff 0)"]
    SE --> OUT["Refreshed LWE (Noise Reset -> Constant)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-fhe-tfhe-blind-rotate-bootstrap/poc.py
python3 -W error -m unittest discover -s Reports/pqc-fhe-tfhe-blind-rotate-bootstrap -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Single Bootstrapping & Key Generation ($n_{\text{LWE}} = 6, N_{\text{RLWE}} = 32, B_g = 16$)

- **Bootstrapping Key Generation:** `2.414 ms`
- **Single Blind Rotation Latency:** `4.161 ms` (`16/16` = **100%** accuracy, avg noise `0.212` in $\mathbb{Z}_{64}$)

### 3.2 Sequential Homomorphic NAND Chain: Bootstrapped vs. Unbootstrapped

| Gate Depth ($d$) | With Bootstrap Acc (%) | Without Bootstrap Acc (%) | With Bootstrap Avg \|Noise\| | Without Bootstrap Avg \|Noise\| |
| :--- | ---: | ---: | ---: | ---: |
| `d = 1` | **100.0%** | `100.0%` | `0.215` | `9.500` |
| `d = 2` | **100.0%** | `50.0%` | `0.104` | `15.000` |
| `d = 3` | **100.0%** | `100.0%` | `0.301` | `14.000` |
| `d = 4` | **100.0%** | `75.0%` | `0.147` | `4.000` |
| `d = 6` | **100.0%** | `50.0%` | `0.234` | `16.000` |
| `d = 8` | **100.0%** | `50.0%` | **`0.245`** | `16.000` |

![TFHE Bootstrap Accuracy](charts/tfhe_bootstrap_accuracy.svg)

![TFHE Noise Reset](charts/tfhe_noise_reset.svg)
