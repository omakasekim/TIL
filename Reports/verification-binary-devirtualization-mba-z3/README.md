# Binary Devirtualization & Mixed Boolean-Arithmetic (MBA) Deobfuscation

> **Level:** PhD Year 4

## 1. Technical Overview

Modern binary obfuscators protect intellectual property and hide malware payloads by translating native instructions into custom bytecode interpreters whose handlers compute **Mixed Boolean-Arithmetic (MBA)** identities over 32-bit bitvectors ($\mathbb{Z}/2^{32}\mathbb{Z}$), mixing bitwise operators (`^`, `&`, `|`, `~`) with modular arithmetic (`+`, `-`, `*`). Recovering clean native code requires algebraic deobfuscation coupled with formal equivalence verification:

- **SiMBA Linear-MBA Synthesis via Möbius Inversion:** Evaluates any black-box $k$-variable linear MBA expression on the $2^k$ Boolean hypercube corners $\{0, 1\}^k$, subtracts the constant term $c_0 = f(\mathbf{0})$, and applies an exact fast Möbius transform over $\mathbb{Z}/2^{32}\mathbb{Z}$ to recover the unique integer coefficients $a_S$ for every bitwise conjunction $\bigwedge_{i \in S} x_i$. Canonical patterns such as $x + y - 2(x \land y)$ are collapsed directly into `x ^ y`.
- **Obfuscated Stack-VM Devirtualization:** `devirtualize()` runs the bytecode on symbols and replaces every handler (`MBA_ADD`, `MBA_SUB`, `MBA_XOR`) by its deobfuscated form, so the whole program becomes `((x + y) ^ (x - y))` without interpreter dispatch overhead.
- **Bitvector Equivalence Check:** Compares each obfuscated MBA expression with its synthesized canonical form on every small input (6-bit values for 2 variables, 4-bit for 3) plus 2,000 randomized 32-bit input vectors. This is a test, not a proof by a solver. It also verifies identical outputs across 5,000 VM vs. devirtualized executions.

```mermaid
flowchart LR
    A["Obfuscated Bytecode & MBA Handlers"] --> B["Truth-Table Sampling on {0,1}^k"]
    B --> C["Exact Mobius Inversion over Z/2^32Z"]
    C --> D["Canonical Form Recovery (SiMBA)"]
    D --> E["Bitvector Equivalence Check"]
    E --> F["Devirtualized Native Expression"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-binary-devirtualization-mba-z3/poc.py
python3 -W error -m unittest discover -s Reports/verification-binary-devirtualization-mba-z3 -v
```

---

## 3. Benchmark Results & Visual Analysis

AST nodes are operators plus operands, counted from the expression text. Measured across 5 obfuscated 32-bit linear MBA benchmarks (2-variable and 3-variable) plus a 5,000-call VM vs. devirtualized throughput benchmark:

| Benchmark | Obfuscated AST Nodes | Deobfuscated Nodes | AST Reduction | Canonical Recovered Form | Synthesis (ms) | Equivalence Checks | Equivalent |
| :--- | ---: | ---: | ---: | :--- | ---: | ---: | :---: |
| `mba_add` | 27 | 3 | **88.9%** | `x + y` | 0.0293 | 6,096 | Yes |
| `mba_sub` | 10 | 3 | **70.0%** | `x - y` | 0.0571 | 6,096 | Yes |
| `mba_xor` | 15 | 3 | **80.0%** | `x ^ y` | 0.028 | 6,096 | Yes |
| `mba_affine` | 29 | 9 | **69.0%** | `3*x - 2*y + 5` | 0.0403 | 6,096 | Yes |
| `mba_3var` | 26 | 5 | **80.8%** | `x + y - z` | 0.0386 | 6,096 | Yes |

- **VM Devirtualization Throughput (5,000 random 32-bit pairs):** Obfuscated MBA-VM completed in **10.5 ms**, whereas the devirtualized form completed in **1.1 ms** (**9.54x** speedup) with 100% bit-exact output agreement.

![MBA AST Compression](charts/mba_ast_compression.svg)

![Devirtualization Speedup](charts/devirt_speedup.svg)
