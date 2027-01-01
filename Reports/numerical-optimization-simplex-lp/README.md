# Numerical Optimization: Tableau Simplex Method & Linear Programming Duality

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Linear Programming (LP) optimizes a linear objective over a convex polytope defined by linear inequalities:
$$\max_{x \ge 0}\ c^T x \quad \text{subject to} \quad A x \le b$$

The **Simplex Method** walks along adjacent vertices (basic feasible solutions) of the polytope until all reduced costs are non-negative. This module implements Tableau Simplex with **Bland's anti-cycling rule** (selecting the smallest-index entering and leaving variables) and extracts the **dual shadow prices** $y^*$ directly from the final slack columns, verifying **Strong Duality** ($c^T x^* = b^T y^*$) and complementary slackness to floating-point precision.

```mermaid
flowchart LR
    LP["Standard-Form LP\nmax c^T x s.t. Ax <= b, x >= 0"] --> Tab["Build Simplex Tableau [A | I | b]"]
    Tab --> Enter["Bland's Rule: First Reduced Cost < 0"]
    Enter -->|"None < 0"| Opt["Optimal x* & Dual Shadow Prices y*\n(Strong Duality: c^T x* == b^T y*)"]
    Enter -->|"Found"| Ratio["Min Ratio Test (b_i / a_ij > 0)"]
    Ratio -->|"No a_ij > 0"| Unb["UNBOUNDED"]
    Ratio -->|"Found"| Pivot["Gauss-Jordan Pivot & Update Basis"]
    Pivot --> Enter
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements `solve_simplex` with Bland's anti-cycling rule, unboundedness detection, a separate `PIVOT_LIMIT` status when the pivot budget runs out, and dual shadow-price extraction. Solves a canonical 3-resource cloud-allocation LP and benchmarks pivot counts and runtime across random feasible LPs from `4×4` to `24×24`.
- [`test_poc.py`](test_poc.py): Verifies primal feasibility ($A x^* \le b$), strong duality ($c^T x^* = b^T y^*$), complementary slackness, unbounded LP detection, and that an unfinished run is not reported as optimal.

```bash
uv run --python 3.12 python -W error Reports/numerical-optimization-simplex-lp/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/numerical-optimization-simplex-lp -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Canonical Cloud Resource Allocation LP

- **Optimal Revenue ($c^T x^*$):** `852.631579` in **3 pivots**
- **Primal Allocation ($x^*$):** `[17.3684, 5.7895, 18.9474]` (GPU / CPU / Memory instances)
- **Dual Shadow Prices ($y^*$):** `[6.6316, 1.2632, 0.9474]` (marginal revenue per unit of Power / Rack / Network)
- **Dual Objective ($b^T y^*$):** `852.631579` (**Duality Gap = `1.1e-13`** before rounding)

### 3.2 Scaling Across LP Dimensions ($n$ variables $\times$ $m$ constraints)

| LP Size ($n \times m$) | Simplex Pivots | Solve Time (ms) | Primal Obj | Dual Obj | Duality Gap | Complementary Slackness |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `4×4` | 4 | 0.017 | 235.3294 | 235.3294 | `2.8e-14` | `5.9e-14` |
| `8×8` | 3 | 0.024 | 234.7105 | 234.7105 | `2.8e-14` | `3.3e-14` |
| `12×12` | 11 | 0.100 | 232.7669 | 232.7669 | `1.4e-13` | `7.0e-14` |
| `16×16` | 10 | 0.162 | 196.5860 | 196.5860 | `0.0` | `2.0e-14` |
| `24×24` | 17 | 0.488 | 215.7773 | 215.7773 | `1.1e-13` | `2.4e-14` |

The last two columns are the largest errors before rounding. Each size is one random LP, so the pivot counts vary from instance to instance and do not show a growth law.

![Simplex Pivots Scaling](charts/simplex_pivots_scaling.svg)

![Simplex Runtime Scaling](charts/simplex_runtime_scaling.svg)
