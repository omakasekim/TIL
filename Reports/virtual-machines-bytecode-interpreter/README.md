# Virtual Machines: Stack-Based Bytecode Compiler & VM vs. AST Tree-Walker

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Language runtimes execute programs either by recursively interpreting Abstract Syntax Trees (ASTs) or by compiling ASTs into flat linear bytecode executed on a virtual machine. This module implements a mini-imperative AST, a recursive Tree-Walking Interpreter, a single-pass Bytecode Compiler with jump backpatching and indexed local variable slots, and a Stack-Based Virtual Machine, verifying exact output equivalence on a modular Fibonacci sum workload.

## Architecture

```mermaid
flowchart LR
    AST["Imperative AST (Assign, While, BinOp)"] --> TW["Tree-Walking Interpreter (dict env)"]
    AST --> Comp["Single-Pass Bytecode Compiler (backpatched jumps)"]
    Comp -->|"Flat Instruction Stream"| VM["Stack-Based Bytecode VM (indexed locals)"]
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Iterative Modular Fibonacci Sum Scaling (Exact Equivalence Verified)

| Loop Iterations ($N$) | AST Tree-Walker (ms) | Stack Bytecode VM (ms) |
|---:|---:|---:|
| 500 | 0.539 | 0.573 |
| 1,500 | 1.588 | 1.733 |
| 3,000 | 3.120 | 3.579 |
| 6,000 | 6.403 | 6.731 |

At `N = 6,000`, the compiled bytecode VM executes `150,013` flat stack instructions in `6.731 ms`.

## Visualizations

![Interpreter Scaling: Tree-Walking AST vs. Stack Bytecode VM](charts/vm_vs_ast_scaling.svg)

![Execution Time at N=6,000 Loop Iterations](charts/vm_speedup_comparison.svg)

## Key Takeaways

- **Single-Pass Compilation** flattens nested control flow (`While`) into linear bytecode with backpatched `JMP_IF_FALSE` / `JMP` offsets and integer-indexed local variable slots.
- **Double-Interpretation Effect:** When hosted inside Python, both interpreters scale linearly ($O(N)$) and run within ~5% of each other (`6.40 ms` vs. `6.73 ms`) because the VM's Python dispatch loop runs atop CPython's own bytecode loop — demonstrating why production VMs (CPython, JVM, LuaJIT) implement the dispatch loop in C or JIT-compiled native code.

## Verification

```bash
python3 Reports/virtual-machines-bytecode-interpreter/poc.py
python3 -m unittest discover -s Reports/virtual-machines-bytecode-interpreter -p "test_*.py"
```
