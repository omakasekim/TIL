# Deadlock Avoidance & Detection: Banker's Algorithm vs. Wait-For Graph

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Concurrent resource managers handle deadlocks either proactively via avoidance or reactively via cycle detection and preemption. This module implements Dijkstra's Banker's Algorithm (safe-sequence verification with tentative allocation rollback) alongside a directed Wait-For Graph (WFG) with 3-color DFS cycle detection and victim preemption, sweeping across resource pool capacities to compare denial rates and deadlock incidence.

## Architecture

```mermaid
flowchart LR
    Req["Resource Request"] --> Mode{"Strategy"}
    Mode -->|"Avoidance"| Banker["Banker's Safety Check"]
    Banker -->|"Safe Sequence Exists"| Grant["Grant Allocation"]
    Banker -->|"Unsafe"| Deny["Deny & Rollback"]
    Mode -->|"Detection"| WFG["Wait-For Graph DFS"]
    WFG -->|"Cycle Found"| Victim["Preempt Victim Process"]
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Contention Sweep (8 Concurrent Processes, 80 Trials per Pool Size)

| Lock Pool Size | Banker's Grant Rate (%) | Banker's Denial Rate (%) | WFG Deadlock Rate (%) | WFG Avg Rollbacks |
|---:|---:|---:|---:|---:|
| 3 locks | 40.31% | 59.69% | 35.00% | 0.350 |
| 5 locks | 57.21% | 42.79% | 42.50% | 0.425 |
| 8 locks | 72.69% | 27.31% | 22.50% | 0.225 |
| 12 locks | 85.03% | 14.97% | 12.50% | 0.125 |

## Visualizations

![Contention Sweep: Banker's Denial Rate vs. WFG Deadlock Rate](charts/deadlock_contention_sweep.svg)

![Banker's Admission Rate Across Lock Pool Sizes](charts/bankers_vs_wfg_rates.svg)

## Key Takeaways

- **Banker's Algorithm** guarantees deadlock-freedom at all times by rejecting unsafe requests (`59.69%` denied at 3 locks, dropping to `14.97%` at 12 locks), at the cost of requiring upfront maximum-claim declarations.
- **Wait-For Graph Detection** allows optimistic concurrency without maximum-claim declarations, resolving deadlocks (`12.5%–42.5%` incidence) via cycle detection and one rollback per cycle (the lowest-numbered process is the victim).
- **Deadlock rate is not monotonic in the pool size:** each lock has one holder, so with 3 locks at most 3 of the 8 processes can be part of a cycle. Over 6,000 trials the rate is about the same at 3 and 5 locks (37%) and then falls (25% at 8, 14% at 12); the gap between 35.00% and 42.50% above is the noise of 80 trials.

## Verification

```bash
python3 Reports/deadlock-bankers-waitfor-graph/poc.py
python3 -m unittest discover -s Reports/deadlock-bankers-waitfor-graph -p "test_*.py"
```
