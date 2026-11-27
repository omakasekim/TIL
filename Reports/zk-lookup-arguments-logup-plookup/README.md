# Lookup Arguments: Plookup vs LogUp (Logarithmic Derivatives)

> **Level:** PhD Year 2

## 1. Technical Overview

Zero-knowledge lookup arguments prove that every element of a witness vector $f \in \mathbb{F}_p^n$ belongs to a preprocessed table $t \in \mathbb{F}_p^d$ without encoding range or bitwise constraints as high-degree arithmetic gates:

- **Plookup (Sorted Grand Product):** Concatenates and sorts $s = \text{sort}_t(f \| t)$ according to table order, then proves multiset equality of adjacent differences via a bivariate grand-product check with Fiat-Shamir challenges $(\beta, \gamma)$. Requires $O((n + d)\log(n + d))$ prover sorting work and separate sorted columns per lookup.
- **LogUp (Logarithmic Derivative Fractional Sum):** Replaces sorting and grand products with the rational identity $\sum_{i=0}^{n-1} \frac{1}{\alpha + f_i} = \sum_{j=0}^{d-1} \frac{m_j}{\alpha + t_j}$ using table multiplicities $m_j$ and Montgomery's batch inversion trick (1 field inversion + $3(k - 1)$ multiplications). Multiple lookup columns share a single table multiplicity vector $m$, dramatically reducing prover cost for multi-column circuits.

```mermaid
flowchart TD
    In["Witness Columns f and Table t"] --> Plook["Plookup: Sort s = sort_t(f || t)"]
    In --> LogUp["LogUp: Count Multiplicities m_j (No Sorting)"]
    Plook --> GP["Grand Product Check with (beta, gamma)"]
    LogUp --> BatchInv["Montgomery Batch Inversion (1 Field Inv)"]
    BatchInv --> FracSum["Fractional Sum: sum 1/(a+f_i) == sum m_j/(a+t_j)"]
    GP --> Ver["Soundness Verified over F_2147483647"]
    FracSum --> Ver
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-lookup-arguments-logup-plookup/poc.py
python3 -W error -m unittest discover -s Reports/zk-lookup-arguments-logup-plookup -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Single-Column Scaling ($|f| = |t| = N$)

| Size $N$ | Plookup Sort Cmps | Plookup Field Ops | Plookup Total Ops | LogUp Field Ops | Plookup (ms) | LogUp (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 108 | 109 | 217 | 102 | 0.052 | 0.030 |
| 32 | 266 | 221 | 487 | 210 | 0.068 | 0.039 |
| 64 | 623 | 445 | 1068 | 421 | 0.131 | 0.064 |
| 128 | 1437 | 893 | 2330 | 845 | 0.283 | 0.118 |
| 256 | 3247 | 1789 | 5036 | 1695 | 0.601 | 0.237 |

### 3.2 Multi-Column Batching ($|t| = 128$, $64$ Lookups / Column)

| Lookup Columns ($k$) | Plookup Total Ops | LogUp Batched Ops | Reduction Ratio |
| :--- | ---: | ---: | ---: |
| 1 | 1665 | 622 | 2.68x |
| 2 | 3327 | 849 | 3.92x |
| 4 | 6640 | 1261 | 5.27x |
| 8 | 13288 | 2043 | 6.50x |

![Plookup vs LogUp Prover Ops](charts/lookup_prover_ops.svg)

![Multi-Column Lookup Batching](charts/lookup_multi_table_scaling.svg)
