# SMT Theory Solver: Congruence Closure for QF_EUF (Uninterpreted Functions)

> **Level:** PhD Year 1

## 1. Technical Overview

The theory of **Quantifier-Free Equality with Uninterpreted Functions (`QF_EUF`)** is the backbone of Nelson-Oppen theory combination in SMT solvers (Z3, cvc5) and hardware/compiler equivalence checking:

- **Congruence Axiom:** For any $k$-ary function symbol $f$, if $a_1 = b_1 \land \dots \land a_k = b_k$, then $f(a_1, \dots, a_k) = f(b_1, \dots, b_k)$.
- **Signature-Table + Use-List Algorithm (Downey-Sethi-Tarjan / Nieuwenhuis-Oliveras):** Terms are hash-consed into a DAG. Each equivalence-class representative maintains a `use_list` of parent function applications, and a `sig_table` maps canonical signatures `(f, (find(a1), ..., find(ak))) -> term_id`. Merging two classes moves the smaller `use_list` into the larger (small-to-large heuristic), rehashes only affected parents, and pushes newly colliding signatures onto a pending worklist.
- **Exact Entailment:** Decides cyclic functional identities such as $f^k(a) = a \land f^m(a) = a \models f^{\gcd(k,m)}(a) = a$ in near-linear $O(n \log n)$ time vs. $O(n^2)$ for naive pairwise fixed-point scans.

```mermaid
flowchart LR
    Eq["Assert Equality (u = v)"] --> Pending["Pending Merge Worklist"]
    Pending --> UF["Union-Find (Small-to-Large Use-List)"]
    UF --> Rehash["Rehash Moved Parent Signatures"]
    Rehash -->|"Signature Collision"| Pending
    Rehash -->|"No Collision"| Update["Insert into Signature Table"]
    Update --> Check["Check Disequalities (find(x) != find(y))"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/smt-congruence-closure-euf/poc.py
python3 -W error -m unittest discover -s Reports/smt-congruence-closure-euf -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Cyclic Entailment Verification (`UNSAT` when negating conclusion)

- $f^5(a) = a \land f^3(a) = a \models f^1(a) = a$: **Verified**
- $f^{12}(a) = a \land f^8(a) = a \models f^4(a) = a$: **Verified**
- $f^{21}(a) = a \land f^{14}(a) = a \models f^7(a) = a$: **Verified**

### 3.2 Naive Pairwise Fixed-Point vs. Signature-Table Congruence Closure

| Term DAG Size `N` | Naive Pairwise Checks `O(n^2)` | Signature-Table Rehashes | Speedup Factor |
| :--- | ---: | ---: | ---: |
| `N = 25` | 380 | **3** | `126.7x` |
| `N = 50` | 1,722 | **16** | `107.6x` |
| `N = 100` | 6,048 | **119** | `50.8x` |
| `N = 160` | 22,143 | **205** | **`108.0x`** |

![EUF Congruence Closure Operations](charts/euf_congruence_ops.svg)

![EUF Speedup Factor](charts/euf_speedup_factor.svg)
