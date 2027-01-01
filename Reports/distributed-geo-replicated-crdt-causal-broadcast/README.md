# Geo-Replicated Operation-Based CRDTs (OR-Set) over Causal Stable Broadcast

> **Level:** PhD Year 4

## 1. Technical Overview

Geo-distributed applications spanning multiple continents face a fundamental trade-off between WAN coordination latency and replica convergence. Strong leader-based consensus (such as Raft/Paxos anchored in US-East) incurs hundreds of milliseconds of WAN forwarding and quorum RTT on every write, whereas **Operation-Based CRDTs over Tagged Causal Stable Broadcast (TCSB)** commit locally in under a millisecond while guaranteeing **Strong Eventual Consistency (SEC)**:

- **Vector-Clock Causal Delivery Guard:** Replicas in 5 global regions (`US-East`, `US-West`, `EU-Central`, `AP-East`, `AP-South`) buffer out-of-order WAN messages in a holdback queue until `msg.vc[src] == local_vc[src] + 1` and `msg.vc[k] <= local_vc[k]` for all `k != src`, preventing causal anomalies even across temporary network partitions.
- **Add-Wins Observed-Remove Set (OR-Set):** Each `ADD` mints a globally unique `(replica_id, seq)` tag; each `REMOVE` tombstones only the tags causally observed at the originating replica, ensuring concurrent `ADD` and `REMOVE` operations commute deterministically without coordination.
- **Causal Stability Tombstone Garbage Collection:** Each replica maintains a peer knowledge matrix `known_vc[peer][k]` to compute the causally stable frontier $\min_r \text{VC}[r][k]$ and safely reclaim tombstones that every replica has already observed, bounding metadata growth.

```mermaid
flowchart LR
    A["Local Write (0.8 ms Commit)"] --> B["Stamp Vector Clock & Unique Tag"]
    B --> C["Async WAN Broadcast (Jitter + Partitions)"]
    C --> D["Holdback Queue: Causal VC Ready?"]
    D -- "No" --> D
    D -- "Yes" --> E["Apply OR-Set Add/Remove Effect"]
    E --> F["Causal Stability Frontier GC (min_r VC)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-geo-replicated-crdt-causal-broadcast/poc.py
python3 -W error -m unittest discover -s Reports/distributed-geo-replicated-crdt-causal-broadcast -v
```

---

## 3. Benchmark Results & Visual Analysis

Simulated over 300 operations in 5 regions with WAN jitter and a temporary partition isolating `AP-South` (all 5 replicas converged to identical 16-element sets with 270 out-of-order messages safely reordered by the causal holdback queue).

The two latency columns are a model, not a measurement. The CRDT column is an assumed 0.8 ms local commit. The leader column is one forwarding round trip to `US-East` plus one majority round trip (84 ms) taken from the one-way delay matrix in `poc.py`:

| Region | Strong Leader (US-East) Write RTT, modelled (ms) | Causal CRDT Local Write, assumed (ms) | Latency Speedup |
| :--- | ---: | ---: | ---: |
| `US-East` | 84.0 | **0.8** | **105x** |
| `US-West` | 152.0 | **0.8** | **190x** |
| `EU-Central` | 168.0 | **0.8** | **210x** |
| `AP-East` | 300.0 | **0.8** | **375x** |
| `AP-South` | 320.0 | **0.8** | **400x** |

- **Causal Stability Tombstone GC:** Without GC, average tombstone metadata grew monotonically to **156.0** entries per replica. With causal-stability GC enabled, **701** stable tombstones were reclaimed across the cluster, shrinking final metadata footprint by **89.9%** down to **15.8** tombstones per replica while preserving exact SEC convergence.

![Geo Write Latency Comparison](charts/geo_write_latency_comparison.svg)

![Causal Tombstone GC](charts/causal_tombstone_gc.svg)
