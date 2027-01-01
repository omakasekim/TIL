# Post-Quantum Lattice Basis Reduction (LLL & BKZ-$\beta$)

> **Level:** PhD Year 2

## 1. Technical Overview

The concrete security of post-quantum lattice cryptography (ML-KEM / Kyber, ML-DSA / Dilithium) is governed by the hardness of finding short vectors (SVP) in $q$-ary lattices via basis reduction:

- **Gram-Schmidt Orthogonalization (GSO) & LLL:** Lenstra-Lenstra-Lovász interleaves Babai size-reduction ($|\mu_{k,j}| \le \frac{1}{2}$) with the Lovász swap condition $\|b_k^*\|^2 \ge (\delta - \mu_{k,k-1}^2)\|b_{k-1}^*\|^2$ ($\delta = 0.99$), preserving the exact lattice determinant while collapsing basis norms by orders of magnitude in polynomial time.
- **BKZ-$\beta$ (Block Korkine-Zolotarev):** Generalizes LLL by running exact Schnorr-Euchner branch-and-bound SVP enumeration over projected sublattices of block size $\beta$ ($\pi_k(b_k), \dots, \pi_k(b_{\min(k+\beta-1, n-1)})$), inserting shorter projected vectors and re-reducing with LLL until convergence.
- **Root Hermite Factor:** Reduction quality is quantified by $\gamma = \left(\|b_0\| / \det(L)^{1/n}\right)^{1/n}$.

```mermaid
flowchart TD
    Raw["Unimodularly Scrambled q-ary Basis B"] --> GSO["Gram-Schmidt Orthogonalization (B*, mu, ||b*||^2)"]
    GSO --> LLL["LLL Loop: Babai Size-Reduce + Lovasz Swap"]
    LLL --> BKZ["BKZ-beta Tour: For Block [k .. k+beta-1]"]
    BKZ --> Enum["Schnorr-Euchner Projected SVP Enumeration"]
    Enum -->|"Shorter Vector Found"| Insert["Insert Vector & Re-LLL (Drop Zero Row)"]
    Insert --> BKZ
    Enum -->|"Tour Converged"| Out["BKZ-Reduced Basis (Preserved det(L))"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-lattice-bkz-lll-basis-reduction/poc.py
python3 -W error -m unittest discover -s Reports/pqc-lattice-bkz-lll-basis-reduction -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Scrambled $q$-ary Lattice Reduction ($q = 1009$, $\delta = 0.99$, $\beta = 6$)

| Dim ($n$) | Raw $\|b_0\|$ | LLL $\|b_0\|$ | BKZ-6 $\|b_0\|$ | LLL RHF ($\gamma$) | BKZ-6 RHF ($\gamma$) | LLL Swaps | BKZ Enum Nodes | LLL (ms) | BKZ-6 (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 6 | 71129.44 | 28.81 | 28.81 | 0.9839 | 0.9839 | 64 | 29 | 0.926 | 1.034 |
| 8 | 14751.36 | 30.00 | 30.00 | 0.9929 | 0.9929 | 164 | 65 | 4.670 | 4.587 |
| 10 | 12947.88 | 24.54 | 24.54 | 0.9745 | 0.9745 | 282 | 298 | 13.177 | 15.710 |
| 12 | 11525.19 | 29.93 | 29.93 | 0.9951 | 0.9951 | 439 | 89 | 32.246 | 35.720 |

In all four lattices LLL alone already finds a shortest vector (checked by full enumeration), so BKZ-6 cannot shorten $b_0$ and the two columns agree; lattices this small do not show BKZ's advantage. BKZ-6 inserts vectors only at $n = 10$, further down the basis. The orthogonality defect $\prod \|b_i\| / \det(L)$ is 1.57, 2.39, 5.27 and 7.73 after LLL, and 1.57, 2.39, 5.57 and 7.73 after BKZ-6.

![Lattice Norm Reduction](charts/lattice_norm_reduction.svg)

![Lattice Root Hermite Factor](charts/lattice_hermite_factor.svg)
