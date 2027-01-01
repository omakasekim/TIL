# Compilers Front-End: Deterministic Lexer, LL(1) & LR(0) Parsers

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Compiler front-ends translate raw character streams into structured derivations in linear time. This module implements a maximal-munch deterministic lexer, an automated `FIRST`/`FOLLOW` set generator and LL(1) predictive table-driven parser with parse-tree evaluation (a grammar that is not LL(1) is refused), and an LR(0) canonical item-set (`CLOSURE`/`GOTO`) shift-reduce automaton, benchmarking parse-time scaling and table footprint across nested expression trees.

## Architecture

```mermaid
flowchart LR
    Src["Source Expression"] --> Lex["Maximal-Munch Lexer"]
    Lex -->|"Token Stream"| LL1["LL(1) Predictive Table Parser (FIRST/FOLLOW)"]
    Lex -->|"Token Stream"| LR0["LR(0) Shift-Reduce Automaton (CLOSURE/GOTO)"]
    LL1 --> Deriv["Top-Down Derivation"]
    LR0 --> Reduce["Bottom-Up Reductions"]
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Linear Parse-Time Scaling vs. Expression Size

| Token Count | LL(1) Predictive Time (ms) | LR(0) Shift-Reduce Time (ms) |
|---:|---:|---:|
| 62 | 0.017 | 0.010 |
| 254 | 0.064 | 0.035 |
| 1,022 | 0.259 | 0.144 |
| 4,094 | 1.049 | 0.583 |

### Static Grammar Table Footprint

| Metric | Count |
|---|---:|
| LL(1) Parse Table Entries | 13 |
| LR(0) Canonical Automaton States | 11 |
| LR(0) Action/Goto Table Entries | 35 |

## Visualizations

![O(N) Parse Time Scaling: LL(1) vs. LR(0)](charts/parser_scaling_ll1_vs_lr0.svg)

![Parser Table Footprint](charts/parser_table_sizes.svg)

## Key Takeaways

- Both **LL(1)** and **LR(0)** scale strictly linearly ($O(N)$): a 66x increase in token count (`62 -> 4,094`) yields ~60x increase in parse time (`0.017 -> 1.049 ms` for LL(1), `0.010 -> 0.583 ms` for LR(0)).
- **LR(0)** achieves ~1.8x faster parsing on the bracketed expression grammar because it avoids epsilon-production stack churn, at the cost of a larger action/goto table (`35` vs. `13` entries).

## Verification

```bash
python3 Reports/lexical-parsing-ll1-lr0/poc.py
python3 -m unittest discover -s Reports/lexical-parsing-ll1-lr0 -p "test_*.py"
```
