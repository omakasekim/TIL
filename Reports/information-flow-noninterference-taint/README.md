# Information Flow Control: Volpano-Smith Security Type System & Noninterference

> **Level:** PhD Year 1

## 1. Technical Overview

**Noninterference** is a hyperproperty requiring that secret (`High`) inputs cannot influence public (`Low`) outputs across any pair of executions agreeing on `Low` inputs. Enforcing it statically requires tracking both **explicit** and **implicit** control-flow channels:

- **Explicit-Only Taint Analysis (Unsound):** Flags direct assignments from `High` expressions to `Low` variables (`l := h`), but misses implicit leaks through secret-dependent branches (`if h > 0 then l := 1 else l := 0`) and secret-bounded loops.
- **Volpano-Smith-Irvine (VSI) Security Type System (Sound):** Propagates a program-counter security label `pc` into every branch and loop body, requiring $\text{level}(e) \sqcup \text{pc} \sqsubseteq \text{level}(x)$ on every assignment `x := e`. Any program accepted by VSI is guaranteed to satisfy termination-insensitive noninterference (0 False Negatives), at the cost of occasional conservative rejections (e.g., `if h > 0 then l := 5 else l := 5`).

```mermaid
flowchart LR
    Prog["Imperative Program + Lattice (L < H)"] --> Exp["Explicit-Only Taint (Ignores pc)"]
    Prog --> VSI["Volpano-Smith Type Checker (Tracks pc)"]
    Prog --> Sem["Semantic Noninterference Oracle (2-Run Hyperproperty)"]
    Exp -->|"3 Missed Implicit Leaks"| Unsound["Unsound (FN = 3)"]
    VSI -->|"0 Missed Leaks"| Sound["Sound Noninterference (FN = 0, FP = 1)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/information-flow-noninterference-taint/poc.py
python3 -W error -m unittest discover -s Reports/information-flow-noninterference-taint -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Soundness Comparison Across 8 Information-Flow Programs

The oracle runs each program on 12 starting states. A run that does not finish within 200 steps has no output and is left out, as termination-insensitive noninterference asks.

| Analyzer | Leaks Caught (TP) | Missed Leaks (FN — Unsound) | Conservative Rejects (FP) |
| :--- | ---: | ---: | ---: |
| **Explicit-Only Taint** | 2 / 5 | **3** (implicit branch, single-arm, loop) | 0 |
| **Volpano-Smith (PC-Tracked)** | **5 / 5** | **0** (Sound) | 1 (`benign_constant_both_arms`) |

![IFC Soundness Comparison](charts/ifc_soundness_comparison.svg)
