# Database Query Optimizer: System-R Dynamic Programming vs. Greedy Join Ordering

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

For an $n$-table join query, the order in which relations are joined can change intermediate result sizes and execution cost by orders of magnitude. This module implements a relational cost-based optimizer comparing:

1. **Declaration-Order Left-Deep (Naive):** Joins tables strictly in SQL `FROM` clause order.
2. **Greedy Join Ordering:** Starts from the smallest relation and iteratively joins the remaining table that minimizes immediate cost in $O(n^2)$ time.
3. **System-R Bottom-Up DP (Left-Deep & Bushy):** Memoizes the optimal plan for every subset $S \subseteq \{T_0, \dots, T_{n-1}\}$ by increasing cardinality $|S| = 2 \dots n$, choosing between Hash Join and Nested Loop Join at every step and penalizing Cartesian products.

```mermaid
flowchart TD
    Q["Join Graph (Tables + Selectivities)"] --> Base["DP Base Case: |S|=1 (Scan Cost)"]
    Base --> Loop["For |S| = 2 .. N"]
    Loop --> LD["Left-Deep Split: (S - {t}) ⋈ {t}  O(n * 2^n)"]
    Loop --> BU["Bushy Split: S1 ⋈ S2  O(3^n)"]
    LD --> Cost["Cost Model: min(HashJoin, NLJ) + Cardinality Est."]
    BU --> Cost
    Cost --> Opt["Optimal Physical Join Tree"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Builds skewed multi-table chain/star schemas with selective cross-links across $N \in \{4, 5, 6, 7, 8\}$ tables, evaluating Naive, Greedy, System-R Left-Deep DP, and System-R Bushy DP on both estimated plan cost and optimization latency.
- [`test_poc.py`](test_poc.py): Verifies the optimality invariant $\text{cost}(\text{Bushy DP}) \le \text{cost}(\text{Left-Deep DP}) \le \text{cost}(\text{Greedy})$, compares both DPs with an exhaustive search over all join trees, and checks complete relation coverage. Greedy is cheaper than Naive on these schemas, but that is not guaranteed for every join graph.

```bash
uv run --python 3.12 python -W error Reports/database-query-optimizer-join-order/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/database-query-optimizer-join-order -v
```

---

## 3. Benchmark Results & Visual Analysis

| Joined Tables | Naive Cost ($\times 10^3$) | Greedy Cost ($\times 10^3$) | Left-Deep DP ($\times 10^3$) | Bushy DP ($\times 10^3$) | Left-Deep Time (ms) | Bushy Time (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 Tables | 66,213.0 | 60,054.2 | 60,054.2 | **40,080.2** | 0.044 | 0.049 |
| 5 Tables | 450,215.7 | 1,680.9 | 982.2 | **505.9** | 0.102 | 0.155 |
| 6 Tables | 450,272.2 | 3,085.6 | 1,038.7 | **562.4** | 0.295 | 0.519 |
| 7 Tables | 450,352.0 | 345.8 | 299.1 | **289.9** | 0.608 | 1.689 |
| 8 Tables | 450,502.0 | 495.8 | 310.8 | **301.7** | 1.497 | 5.594 |

On the 6-table schema, Bushy DP discovers independent selective sub-joins (`(T2 ⋈ T3)` and `(T0 ⋈ T4)`), reducing plan cost by **5.5× vs. Greedy** and **800× vs. Naive** while completing in 0.52 ms.

![Join Plan Costs Comparison](charts/join_plan_costs.svg)

![Optimizer Runtime Scaling](charts/optimizer_runtime_scaling.svg)
