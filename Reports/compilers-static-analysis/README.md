# Graduate Compilers & Static Analysis: SSA Construction & Interval Abstract Interpretation

> **Level:** Master's Year 1

## 1. Technical Overview

1. **Minimal SSA Form (Dominators & Dominance Frontiers):** Computes strict dominator trees and iterated dominance frontiers (`DF+`) to insert minimal `Phi` nodes at CFG join points (`loop_hdr`, `latch`).
2. **Abstract Interpretation (Interval Lattice `[lo, hi]`):** Soundly over-approximates program variable ranges with lattice join (`⊔`) and widening (`∇`) to statically prove buffer bounds safety or detect integer underflows (such as negative lengths passed to memory copy routines).
3. **SSA Optimization Pipeline:** Combines Constant Propagation/Folding with backward Dead Code Elimination (DCE).

```mermaid
flowchart TD
    E["entry"] --> H["loop_hdr (Phi: x, i)"]
    H --> T["then (def x)"]
    H --> EL["else (def x)"]
    T --> L["latch (Phi: x, def i)"]
    EL --> L
    L --> H
    H --> EX["exit"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Graduate/03-compilers-static-analysis/poc.py
python3 -W error -m unittest discover -s Graduate/03-compilers-static-analysis -v
```

---

## 3. Benchmark Results & Visual Analysis

- **SSA `Phi` Placement:** Variable `x` (`entry`, `then`, `else`) → `Phi` at `["latch", "loop_hdr"]`; loop counter `i` → `Phi` at `["loop_hdr"]`.
- **Interval Bounds Verification (64-byte buffer):**
  - `[16, 48] - [0, 16] = [0, 48]` → **Provably Safe** (`within [0, 63]`).
  - `[16, 48] - [0, 64] = [-48, 48]` → **Unsafe (Potential Integer Underflow)**.
- **Constant Folding + DCE (`N=200`):** Reduces IR instruction count by **67.33%**.

![IR Optimization Reduction](charts/ir_optimization_reduction.svg)

![Interval Abstract Bounds](charts/interval_abstract_bounds.svg)
