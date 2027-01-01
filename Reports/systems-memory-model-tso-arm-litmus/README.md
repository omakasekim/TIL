# Weak Memory Models (SC vs x86-TSO vs ARMv8) & Litmus Verifier

> **Level:** PhD Year 2

## 1. Technical Overview

Modern multicore processors relax **Sequential Consistency (SC)** for performance, exposing subtle concurrency behaviors captured by canonical **litmus tests**:

- **SC (Sequential Consistency):** Global atomic memory interleaving; forbids all four weak outcomes (`SB`, `MP`, `LB`, `IRIW`).
- **x86-TSO (Total Store Order):** Models per-core FIFO store buffers with store-load forwarding and `MFENCE` buffer draining. Permits **Store Buffering (`SB`: `r0=0, r1=0`)** while preserving multi-copy atomicity and store-store / load-load ordering (forbidding `MP`, `LB`, `IRIW`).
- **ARMv8 / Non-MCA Relaxed:** Models out-of-order independent instruction issue and non-multi-copy-atomic asynchronous write propagation, permitting `SB`, `MP`, `LB`, and `IRIW` unless `DMB` memory barriers are inserted to restore SC outcomes. Stores to one address still reach every core in one order. Non-atomic propagation is how ARMv7 and POWER behave. Armv8 since its 2017 revision is other-multi-copy-atomic, yet it allows the same four plain outcomes (`IRIW` through load reordering).

```mermaid
flowchart TD
    Prog["Litmus Program (SB / MP / LB / IRIW)"] --> SC["SC Explorer: Global Memory Interleaving"]
    Prog --> TSO["x86-TSO Explorer: Per-Core FIFO Store Buffers + MFENCE"]
    Prog --> ARM["ARMv8 Explorer: Out-of-Order Issue + Non-MCA Propagation + DMB"]
    SC --> Out["Compare Reachable Final Register Outcomes & State Space"]
    TSO --> Out
    ARM --> Out
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-memory-model-tso-arm-litmus/poc.py
python3 -W error -m unittest discover -s Reports/systems-memory-model-tso-arm-litmus -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Exhaustive Operational Exploration of Canonical Litmus Tests

| Litmus Test | Weak Outcome | SC Allowed | x86-TSO Allowed | ARMv8 Allowed | ARMv8 + DMB | SC / TSO / ARM Outcomes | ARM Explored States |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | ---: |
| **SB** (Store Buffering) | `r0=0, r1=0` | False | **True** | **True** | False | 3 / 4 / 4 | 49 |
| **MP** (Message Passing) | `r0=1, r1=0` | False | False | **True** | False | 3 / 3 / 4 | 49 |
| **LB** (Load Buffering) | `r0=1, r1=1` | False | False | **True** | False | 3 / 3 / 4 | 49 |
| **IRIW** (Non-MCA) | `r0=1,r1=0,r2=1,r3=0` | False | False | **True** | False | 15 / 15 / 16 | 2916 |

![Memory Model Litmus Outcomes](charts/memory_model_litmus_outcomes.svg)

![Memory Model Explored States](charts/memory_model_fence_cost.svg)
