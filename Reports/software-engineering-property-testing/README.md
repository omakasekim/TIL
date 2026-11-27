# Software Engineering: Property-Based Testing, Shrinking & Mutation Testing

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Hand-written example-based unit tests routinely miss edge cases such as duplicate values, negative numbers, empty inputs, or long-array boundary bugs. This module implements a QuickCheck/Hypothesis-style property-based testing engine with delta-debugging & simultaneous-value shrinking, evaluated against a 10-mutant mutation-testing benchmark comparing a 3-case example suite against randomized invariant testing.

## Architecture

```mermaid
flowchart LR
    Gen["Random Input Generator (lists, ints)"] --> Prop["Invariant Oracle (sorted + length + multiset)"]
    Prop -->|"Pass"| Next["Next Trial (up to 120)"]
    Prop -->|"Fail"| Shrink["Delta-Debugging & Value Shrinker"]
    Shrink --> Min["Minimal Counterexample (e.g., [0, 0])"]
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Mutation Testing Kill Rate (10 Injected Sorting Mutants)

| Test Suite | Mutants Killed (%) | Avg Failing Input Length | Avg Shrunk Length |
|---|---:|---:|---:|
| Example-Based Suite (3 cases) | 10.0% | — | — |
| Property-Based Suite (120 trials) | 100.0% | 17.6 | 3.0 |

## Visualizations

![Mutation Testing Kill Rate](charts/mutation_kill_rate.svg)

![Counterexample Shrinking Effectiveness](charts/counterexample_shrinking.svg)

## Key Takeaways

- **Property-Based Testing** kills `100%` of the 10 injected mutants (vs. `10%` for the hand-written 3-case example suite) by checking universal invariants (monotonicity + multiset preservation).
- **Automated Shrinking** reduces noisy random counterexamples from an average of `17.6` elements down to `3.0` elements — for example collapsing the deduplication mutant `m2_dedup_elements` directly to `[0, 0]`.

## Verification

```bash
python3 Reports/software-engineering-property-testing/poc.py
python3 -m unittest discover -s Reports/software-engineering-property-testing -p "test_*.py"
```
