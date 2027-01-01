# Distributed RPC: Circuit Breakers, Exponential Backoff & Retry Storms

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

When a downstream microservice experiences a transient outage or brownout, naive immediate retries amplify inbound load by up to $R\times$ (a **retry storm**), preventing the service from recovering even after the root cause clears. Production RPC stacks combine two defenses:

1. **Full-Jitter Exponential Backoff:** Spreads retry attempts across exponentially widening randomized windows $[1, \min(B_{\max}, 2^k)]$ to decorrelate synchronized client waves.
2. **Circuit Breaker State Machine:** Monitors a sliding window of recent RPC outcomes. When the failure rate breaches a threshold, the breaker trips `CLOSED -> OPEN`, shedding load locally in ~1 ms. After a cooldown period, it enters `HALF_OPEN` and admits a bounded number of probe requests before closing again.

```mermaid
stateDiagram-v2
    [*] --> CLOSED
    CLOSED --> OPEN: failure_rate >= 50% (window=15)
    OPEN --> HALF_OPEN: cooldown_ticks elapsed
    HALF_OPEN --> CLOSED: 3 consecutive probes succeed
    HALF_OPEN --> OPEN: any probe fails
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Simulates 100 ticks of 12 RPS traffic against a capacity-limited downstream RPC server (`capacity=18/tick`) with a hard outage during ticks 30–54 and load-induced overload collapse. Compares `naive_retry`, `jitter_backoff`, and `circuit_breaker`.
- [`test_poc.py`](test_poc.py): Unit-tests all Circuit Breaker state transitions (`CLOSED -> OPEN -> HALF_OPEN -> CLOSED`) and verifies backend load shedding and p95 latency reduction.

```bash
uv run --python 3.12 python -W error Reports/distributed-rpc-circuit-breaker/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/distributed-rpc-circuit-breaker -v
```

---

## 3. Benchmark Results & Visual Analysis

| Policy | Total Requests | Backend Calls | Calls During Outage (ticks 30–54) | Fast-Shed Requests | Goodput (%) | p50 Latency (ms) | p95 Latency (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Naive Immediate Retry | 1,200 | 1,805 | 864 | 0 | 76.25% | 15.93 | 250.00 |
| Full-Jitter Backoff | 1,200 | 1,809 | 830 | 0 | 78.42% | 15.91 | 250.00 |
| **Circuit Breaker + Backoff** | 1,200 | **866** | **10** | **360** | 70.00% | **13.78** | **17.58** |

Against naive retries, the Circuit Breaker cuts backend calls by **52%** over the whole run (1,805 → 866) and by **99%** during the outage (864 → 10). Client p95 latency falls from **250.0 ms** (timeout) to **17.58 ms**, because calls fail fast locally while the downstream is unavailable. Latency here is that of a request's last attempt; time spent on earlier attempts and back-off is not added.

The price is goodput: **70.00%** against 76.25% and 78.42%. The breaker sheds 360 requests, some of which a retry would have carried past the end of the outage.

![RPC Resilience Summary](charts/rpc_resilience_summary.svg)

![Backend Load Timeline](charts/backend_load_timeline.svg)
