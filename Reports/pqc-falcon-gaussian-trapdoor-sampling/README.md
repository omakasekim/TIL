# FALCON / GPV Lattice Trapdoor & Discrete Gaussian Sampling

> **Level:** PhD Year 3

## 1. Technical Overview

FALCON (NIST FIPS 206) implements hash-and-sign lattice signatures over NTRU lattices using the **Gentry-Peikert-Vaikuntanathan (GPV)** framework and **Klein's randomized nearest-plane discrete Gaussian sampler**:

- **NTRU Trapdoor Basis:** Takes a fixed short pair $f = 2 + X$, $g = 1 + X - X^2$ in $\mathbb{Z}[X]/(X^d + 1)$ with $d = 4$ and solves the NTRU equation $fG - gF = q$ ($q = 12289$) to build the secret $2d \times 2d$ trapdoor basis $B = \begin{pmatrix} g & -f \\ G & -F \end{pmatrix}$ spanning the $q$-ary lattice $\Lambda_q^\perp(h)$ where $h = g f^{-1} \bmod q$.
- **Why Babai Rounding Leaks the Secret Basis:** Deterministic Babai nearest-plane rounding maps signatures into the fundamental parallelepiped $\mathcal{P}(B^*)$ whose directional variances scale as $\|b_i^*\|^2 / 12$, directly exposing the secret NTRU basis geometry.
- **GPV / Klein Discrete Gaussian Sampling:** Samples each orthogonal coefficient from $D_{\mathbb{Z}, \sigma / \|b_i^*\|, c_i}$ with $\sigma \ge \eta_\varepsilon(\mathbb{Z}) \cdot \max_i \|b_i^*\|$. The resulting signature distribution is a **spherical discrete Gaussian** independent of the trapdoor basis (anisotropy ratio $\approx 1.3 - 1.5$ vs. $> 3.3 \times 10^6$ for Babai rounding).

```mermaid
flowchart LR
    MSG["Message m -> Hash c = H(m) mod q"] --> GSO["Gram-Schmidt Orthogonalized Trapdoor B*"]
    GSO --> KLEIN["Klein / GPV Randomized Nearest-Plane D_{Z, sigma/||b_i*||}"]
    KLEIN --> SIG["Spherical Signature s = (s1, s2): s1 + s2*h == c mod q"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-falcon-gaussian-trapdoor-sampling/poc.py
python3 -W error -m unittest discover -s Reports/pqc-falcon-gaussian-trapdoor-sampling -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Secret Trapdoor Leakage & Signature Norm ($q = 12289$, $8 \times 8$ NTRU Lattice, $\min \|b_i^*\| = 2.65$, $\max \|b_i^*\| = 4644.81$)

| Sampler Configuration | Gaussian Width $\sigma$ | Avg Signature Norm $\|s\|_2$ | Directional Variance Anisotropy (Max/Min) | Trapdoor Security |
| :--- | ---: | ---: | ---: | :--- |
| `Babai Rounding` | Deterministic | `2,471.5` | **`3,310,963.58`** | Leaks secret $B$ |
| `GPV 1.2x GS` | `5,573.8` | `15,278.1` | **`1.48`** | Spherical (Safe) |
| `GPV 1.5x GS` | `6,967.2` | `19,243.4` | **`1.47`** | Spherical (Safe) |
| `GPV 2.0x GS` | `9,289.6` | `24,742.0` | **`1.33`** | Spherical (Safe) |
| `GPV 2.5x GS` | `11,612.0` | `30,824.7` | **`1.38`** | Spherical (Safe) |

Each row uses 120 signatures. A perfectly spherical Gaussian measured the same way gives a ratio of about 1.4 (1.2 to 1.7 in 90% of cases), so the GPV rows show no direction. For Babai rounding, theory gives $(4644.81 / 2.65)^2 \approx 3.1 \times 10^6$.

![FALCON Anisotropy Leakage](charts/falcon_anisotropy_leakage.svg)

![FALCON Signature Norms](charts/falcon_signature_norms.svg)
