# Supersingular Elliptic Curve Isogeny Graphs & CGL Hash Walk

> **Level:** PhD Year 2

## 1. Technical Overview

Supersingular isogeny graphs over $\mathbb{F}_{p^2}$ ($p \equiv 3 \pmod 4$) are optimal **Ramanujan expanders** underlying post-quantum isogeny cryptography (CGL hash functions, SQIsign):

- **Exact $\mathbb{F}_{p^2}$ & 2-Torsion Splitting:** Starting from the canonical supersingular curve $E_0 : y^2 = x^3 + x$ ($j = 1728$), all three 2-torsion points $(x_k, 0)$ are $\mathbb{F}_{p^2}$-rational and found by splitting $x^3 + A x + B = 0$ via Cantor-Zassenhaus GCD over $\mathbb{F}_{p^2}[x]$.
- **Vélu's 2-Isogeny Formulas:** For each 2-torsion point $P = (x_0, 0)$, Vélu's formula computes the codomain curve $A' = A - 5(3x_0^2 + A)$ and $B' = B - 7 x_0 (3x_0^2 + A)$ and its $j$-invariant, yielding a 3-regular directed graph with $\lfloor p/12 \rfloor + O(1)$ vertices (Eichler-Deuring mass formula).
- **Charles-Goren-Lauter (CGL) Non-Backtracking Walk:** Each input bit selects one of the two non-dual outgoing 2-isogenies. Rapid Ramanujan mixing drives the Total Variation Distance (TVD) from uniform below 0.07 within 12 steps even for $|V| = 71$. Long walks do not become exactly uniform: $j = 1728$ and $j = 0$ have extra automorphisms and get weight $1/2$ and $1/3$.

```mermaid
flowchart LR
    E0["Supersingular Curve E_0: y^2 = x^3 + x (j = 1728)"] --> Roots["Split x^3 + Ax + B = 0 in F_{p^2}"]
    Roots --> Velu["Apply Velu 2-Isogeny Formula for 3 Torsion Points"]
    Velu --> Graph["3-Regular Ramanujan Graph (|V| ~ p/12)"]
    Graph --> CGL["CGL Non-Backtracking Walk (1 bit -> 2 choices)"]
    CGL --> Mix["Rapid TVD Decay to a Near-Uniform Limit"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-isogeny-supersingular-walk/poc.py
python3 -W error -m unittest discover -s Reports/pqc-isogeny-supersingular-walk -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Supersingular 2-Isogeny Graph Structure & Non-Backtracking Mixing

| Prime ($p$) | Vertices ($\|V\|$) | $p / 12$ | Diameter | TVD ($k=4$) | TVD ($k=8$) | TVD ($k=12$) | TVD Limit ($k \to \infty$) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 107 | 10 | 8.9 | 5 | 0.33333 | 0.15000 | 0.10690 | 0.10566 |
| 227 | 20 | 18.9 | 7 | 0.55000 | 0.17083 | 0.06250 | 0.05575 |
| 419 | 36 | 34.9 | 10 | 0.69444 | 0.18056 | 0.05230 | 0.03163 |
| 839 | 71 | 69.9 | 9 | 0.85915 | 0.24296 | 0.06659 | 0.01624 |

For $p = 107$ the walk is already at its limit after 12 steps; the limit shrinks as the graph grows.

![Supersingular Isogeny Mixing TVD](charts/isogeny_mixing_tvd.svg)

![Supersingular Graph Size Scaling](charts/isogeny_graph_size_scaling.svg)
