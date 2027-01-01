# Dynamic Programming & String Matching: KMP, Boyer-Moore & Levenshtein Edit Distance

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Exact substring search and approximate sequence alignment illustrate two complementary algorithmic paradigms: linear-time finite-automaton/skip matching and dynamic programming with rolling state compression. This module implements Naive $O(NM)$, Knuth-Morris-Pratt (KMP) $O(N+M)$, and Boyer-Moore-Horspool exact matchers alongside full 2D vs. rolling 2-row $O(\min(N,M))$-space Levenshtein Edit Distance, and an edit-script backtrace over the full table.

## Architecture

```mermaid
flowchart LR
    subgraph Exact["Exact String Matching"]
        Naive["Naive Scan O(N*M)"]
        KMP["KMP Prefix-Function (LPS) O(N+M)"]
        BMH["Boyer-Moore-Horspool Bad-Char Skip"]
    end
    subgraph DP["Approximate Sequence Alignment"]
        Full["Wagner-Fischer Full 2D DP O(N*M) Space"]
        Roll["Rolling 2-Row DP O(min(N,M)) Space"]
    end
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Exact String Matching Character Comparisons

| Corpus | Naive $O(NM)$ | KMP $O(N+M)$ | Boyer-Moore-Horspool |
|---|---:|---:|---:|
| Repetitive Adversarial (`3,720` chars, `m=30`) | 58,965 | 3,840 | 3,720 |
| 16-Char Random Text (`8,000` chars, `m=24`) | 8,535 | 8,507 | 947 |

### Levenshtein Edit Distance (`180 x 180` DNA Sequences, Distance = `99`)

| Implementation | DP Cells Allocated | Elapsed Time (ms) | Memory Reduction |
|---|---:|---:|---:|
| Full 2D DP Table | 32,761 | 3.671 | 1.0x |
| Rolling 2-Row DP | 362 | 2.726 | 90.5x |

## Visualizations

![Exact String Matching Character Comparisons](charts/string_matching_comparisons.svg)

![Levenshtein Edit Distance Memory Footprint](charts/edit_distance_memory.svg)

## Key Takeaways

- **KMP** eliminates quadratic backtracking on repetitive inputs (`3,840` vs. `58,965` comparisons — a `15.4x` reduction).
- **Boyer-Moore-Horspool** achieves sublinear character inspection on larger alphabets (`947` comparisons across `8,000` characters, `~9x` fewer than Naive/KMP).
- **Rolling 2-Row DP** cuts edit-distance memory by `90.5x` (`32,761 -> 362` cells) while also running faster (`2.726 ms` vs. `3.671 ms`) due to better cache locality.

## Verification

```bash
python3 Reports/dynamic-programming-string-matching/poc.py
python3 -m unittest discover -s Reports/dynamic-programming-string-matching -p "test_*.py"
```
