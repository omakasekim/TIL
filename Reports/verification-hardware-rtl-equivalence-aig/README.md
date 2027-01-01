# Hardware RTL Formal Equivalence Checking via AIG Miter & DPLL SAT

> **Level:** PhD Year 4

## 1. Technical Overview

Combinational Equivalence Checking (CEC) formally proves that an optimized hardware RTL implementation (such as a parallel Carry-Lookahead Adder) is bit-for-bit identical to a golden reference architecture (such as a Ripple-Carry Adder) across all $2^{2w}$ input vectors without exhaustive simulation:

- **And-Inverter Graph (AIG) with Structural Hashing (`strash`):** Represents Boolean netlists exclusively using 2-input `AND` gates and complement-bit edges (even literals for positive polarity, odd for negated). Canonicalized structural hashing and constant propagation merge isomorphic sub-circuits across both adders on the fly.
- **Miter Construction & Tseitin CNF Encoding:** Connects the $w+1$ output bits of the Ripple-Carry Adder (RCA) and Carry-Lookahead Adder (CLA) through bitwise `XOR` comparators combined into a single `OR` miter output, then translates the cone of influence into a linear-size DIMACS CNF formula via Tseitin transformation.
- **DPLL SAT Proof & Counterexample Generation:** A pure-Python DPLL solver with unit propagation proves `UNSAT` (meaning no input can ever make RCA and CLA differ) or returns `SAT` with a concrete violating $(A, B)$ input pair when a subtle carry-out bug is injected into the CLA MSB logic.

```mermaid
flowchart LR
    A["Golden RTL (Ripple-Carry Adder)"] --> C["Shared AIG Manager (strash)"]
    B["Optimized RTL (Carry-Lookahead Adder)"] --> C
    C --> D["Miter Output: OR_i (RCA_i XOR CLA_i)"]
    D --> E["Tseitin CNF Encoder"]
    E --> F["DPLL SAT Solver (Unit Prop)"]
    F -- "UNSAT" --> G["Formally Equivalent (All 2^(2w) Inputs)"]
    F -- "SAT" --> H["Concrete Counterexample (A, B)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-hardware-rtl-equivalence-aig/poc.py
python3 -W error -m unittest discover -s Reports/verification-hardware-rtl-equivalence-aig -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured across 2-bit through 6-bit datapaths proving RCA $\equiv$ CLA, plus a 4-bit bug-injected CLA test:

| Datapath Width | Input Space ($2^{2w}$) | Raw AND Ops | Unique AIG Nodes | `strash` Hits | CNF Clauses | Proof Time (ms) | Result |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 2-bit | 16 | 47 | 14 | 33 | 2 | 0.051 | **UNSAT (Equiv)** |
| 3-bit | 64 | 73 | 32 | 41 | 65 | 1.643 | **UNSAT (Equiv)** |
| 4-bit | 256 | 102 | 57 | 45 | 137 | 14.925 | **UNSAT (Equiv)** |
| 5-bit | 1,024 | 134 | 85 | 49 | 218 | 97.810 | **UNSAT (Equiv)** |
| 6-bit | 4,096 | 169 | 116 | 53 | 308 | 524.688 | **UNSAT (Equiv)** |
| 4-bit (Bugged CLA) | 256 | 102 | 56 | 46 | 134 | 0.506 | **SAT: `(A=15, B=9)`** |

Structural hashing eliminates 31%–70% of raw `AND` gate allocations by sharing propagate/generate sub-expressions between RCA and CLA. At 2 bits it reduces the miter to the constant 0 on its own, so only the two unit clauses of the constant and the target remain for the solver. On the 4-bit bug-injected CLA (missing MSB carry-out generate term, wrong exactly when both top bits are 1), DPLL finds the counterexample `A = 15, B = 9` in **0.506 ms**.

![AIG Strash Compression](charts/aig_strash_compression.svg)

![AIG CEC Latency](charts/aig_cec_latency.svg)
