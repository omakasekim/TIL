# Observability: Distributed Tracing (W3C TraceContext) & HDR Histograms

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Debugging tail-latency SLO breaches across microservices requires correlating causal spans and measuring extreme quantiles (`p99`, `p99.9`) without unbounded memory:

1. **W3C TraceContext & Critical Path Analysis:** Propagates `traceparent: 00-<trace_id>-<span_id>-01` across RPC boundaries to reconstruct the distributed call DAG and isolate the synchronous **critical path** responsible for end-to-end latency: the last child to finish, then the last child that finished before that one started, and so on back to the start of the trace.
2. **High Dynamic Range (HDR) Histogram:** Uses logarithmic power-of-two buckets subdivided into linear sub-buckets (`128` sub-buckets per octave) to maintain `< 0.5%` relative error across 6+ orders of magnitude in $O(1)$ memory — eliminating the catastrophic tail blindness of small reservoir samples.

```mermaid
flowchart LR
    GW["api-gateway (0-84ms)"] ==> Auth["auth-svc (2-14ms)"]
    GW ==> Ord["order-svc (15-80ms)"]
    Ord --> Cache["inventory-cache (18-26ms)"]
    Ord ==> DB["postgres-primary (18-76ms)\n[CRITICAL PATH]"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements W3C `traceparent` parsing/serialization, critical-path DAG attribution, and `HDRHistogram` vs. `reservoir_sample(k=100)` across 10,000 bimodal microservice latencies (98.5% ~10 ms fast path, 1.5% 180–600 ms tail spikes).
- [`test_poc.py`](test_poc.py): Verifies W3C header round-trip and rejection of malformed headers, critical-path identification with parallel and sequential children, and `< 2%` HDR p99 relative error.

```bash
uv run --python 3.12 python -W error Reports/observability-distributed-tracing-hdr/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/observability-distributed-tracing-hdr -v
```

---

## 3. Benchmark Results & Visual Analysis

Critical path: `api-gateway -> auth-svc -> order-svc -> postgres-primary` (**84.0 ms** in total). `auth-svc` is on it because `order-svc` starts only after it ends; `inventory-cache` runs beside `postgres-primary` and ends first, so it is not.

| Service on the Critical Path | Self Time (ms) |
| :--- | ---: |
| `api-gateway` | 7.0 |
| `auth-svc` | 12.0 |
| `order-svc` | 7.0 |
| `postgres-primary` | **58.0** |

HDR Histogram used only **394 sparse buckets** for 10,000 observations.

| Quantile | Exact (ms) | HDR Histogram (ms) | HDR Error (%) | Reservoir $k=100$ (ms) | Reservoir Error (%) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `p50` | 10.036 | 10.031 | **0.05%** | 10.601 | 5.63% |
| `p95` | 14.043 | 14.031 | **0.09%** | 14.025 | 0.13% |
| `p99` | 285.563 | 285.000 | **0.20%** | 16.457 | 94.24% |
| `p99.9` | 568.742 | 570.000 | **0.22%** | 17.588 | 96.91% |

Reservoir sampling ($k=100$) completely misses the 1.5% bimodal tail spike (**96.9% error at p99.9**), while HDR tracks `p99.9` within **0.22%**.

![HDR Tail Latency Accuracy](charts/hdr_tail_latency_accuracy.svg)

![HDR vs Reservoir Relative Error](charts/hdr_relative_error.svg)
