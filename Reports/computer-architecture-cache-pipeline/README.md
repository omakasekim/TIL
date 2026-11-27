# Computer Architecture: Pipeline Forwarding, Branch Prediction & Cache Associativity

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Instruction-level parallelism and memory hierarchy design dominate single-core processor performance. This module models three foundational microarchitectural mechanisms: a 5-stage in-order pipeline (`IF -> ID -> EX -> MEM -> WB`) comparing raw Read-After-Write (RAW) hazard stalls with and without `EX/MEM` and `MEM/WB` forwarding; static, 2-bit bimodal, and 8-bit GShare branch predictors on correlated loop traces; and a set-associative LRU cache simulator exposing conflict-miss thrashing under power-of-2 strided accesses.

## Architecture

```mermaid
flowchart LR
    IF["IF: Fetch + Branch Predictor (GShare)"] --> ID["ID: Decode & Hazard Detect"]
    ID --> EX["EX: ALU"]
    EX --> MEM["MEM: Set-Associative LRU Cache"]
    MEM --> WB["WB: Register Writeback"]
    EX -. "EX/MEM Forwarding" .-> EX
    MEM -. "MEM/WB Forwarding" .-> EX
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### 5-Stage Pipeline RAW Hazard & Forwarding (200 Instructions)

| Configuration | Total Cycles | Stall Cycles | CPI |
|---|---:|---:|---:|
| Without Forwarding | 504 | 300 | 2.520 |
| With `EX/MEM` & `MEM/WB` Forwarding | 254 | 50 | 1.270 |

### Branch Predictor Accuracy (2,400 Correlated + Loop Branches)

| Predictor | Accuracy (%) |
|---|---:|
| Static Not-Taken | 33.33% |
| 2-Bit Bimodal Counter | 58.29% |
| GShare (8-bit GHR XOR PC) | 99.46% |

### 16 KiB Cache Hit Rate vs. Associativity (Power-of-2 Strided 4-Array Access)

| Associativity | Hit Rate (%) | Total Misses |
|---|---:|---:|
| 1-Way (Direct-Mapped) | 0.00% | 10,240 |
| 2-Way LRU | 0.00% | 10,240 |
| 4-Way LRU | 97.50% | 256 |
| 8-Way LRU | 97.50% | 256 |

## Visualizations

![Branch Prediction Accuracy on Correlated + Loop Workload](charts/branch_predictor_accuracy.svg)

![16 KiB Cache Hit Rate vs. Associativity](charts/cache_associativity_misses.svg)

## Key Takeaways

- **Data Forwarding** cuts CPI nearly in half (`2.52 -> 1.27`), eliminating ALU-to-ALU stalls and leaving only unavoidable 1-cycle load-use bubbles.
- **GShare** captures cross-branch correlation via global history XORed with PC, boosting accuracy from `58.29%` (bimodal) to `99.46%`.
- **4-Way Set Associativity** completely eliminates thrashing conflict misses when 4 strided arrays alias onto the same cache sets (`0.0% -> 97.5%` hit rate).

## Verification

```bash
python3 Reports/computer-architecture-cache-pipeline/poc.py
python3 -m unittest discover -s Reports/computer-architecture-cache-pipeline -p "test_*.py"
```
