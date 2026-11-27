# Concurrency Primitives: Mesa Monitor, Writer-Preferring RWLock & Reusable Barrier

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Correct shared-memory concurrency requires higher-level synchronization abstractions built atop mutexes and condition variables. This module implements a Mesa-semantics Monitor bounded FIFO buffer (with `while`-loop predicate re-verification against spurious wakeups), a Writer-Preferring Read-Write Lock preventing writer starvation, and a generation-based Reusable Phase Barrier for bulk-synchronous multi-thread phases.

## Architecture

```mermaid
flowchart LR
    subgraph Monitor["Mesa Monitor Bounded Buffer"]
        Prod["Producer put()"] --> CondF["not_full Condition"]
        CondF --> Ring["Fixed FIFO Buffer"]
        Ring --> CondE["not_empty Condition"]
        CondE --> Cons["Consumer get()"]
    end
    subgraph Sync["Additional Primitives"]
        RW["Writer-Preferring RWLock"]
        Bar["Generation-Based Reusable Barrier"]
    end
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Coarse Mutex vs. Writer-Preferring RWLock (4 Threads x 800 Ops)

| Workload Mix | Coarse Mutex (ms) | Writer-Preferring RWLock (ms) |
|---|---:|---:|
| 95% Read | 0.54 | 1.63 |
| 70% Read | 0.51 | 1.57 |
| 30% Read | 0.50 | 1.58 |

### Monitor & Reusable Barrier Microbenchmarks

| Benchmark | Elapsed Time (ms) |
|---|---:|
| Mesa Monitor Bounded Buffer (1,500 items) | 1.49 |
| Reusable Barrier (4 threads x 60 phases) | 0.68 |

## Visualizations

![Mutex vs. Writer-Preferring RWLock Latency](charts/rwlock_vs_mutex_mixes.svg)

![Synchronization Primitive Microbenchmarks](charts/monitor_barrier_latency.svg)

## Key Takeaways

- **Short critical sections** under Python's GIL favor a single coarse mutex (`~0.51 ms`) over a user-space RWLock (`~1.58 ms`), illustrating Amdahl's overhead when lock bookkeeping exceeds critical-section work.
- **Writer-Preferring RWLocks** guarantee bounded writer wait time by blocking newly arriving readers whenever `_writers_waiting > 0`.
- **Generation-counted Barriers** prevent fast threads from lapping slow threads across consecutive phases (`60` phases across `4` threads in `0.68 ms`).

## Verification

```bash
python3 Reports/concurrency-monitors-rwlock-barrier/poc.py
python3 -m unittest discover -s Reports/concurrency-monitors-rwlock-barrier -p "test_*.py"
```
