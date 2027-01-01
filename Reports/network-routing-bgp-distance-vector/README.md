# Network Routing: Distance-Vector Poison Reverse & BGP Path-Vector

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Distributed routing protocols must converge quickly after topology changes without forming forwarding loops. This module implements a Bellman-Ford Distance-Vector simulator contrasting Naive DV count-to-infinity behavior against Split-Horizon with Poison Reverse on a link-failure topology, alongside an AS-level BGP-4 Path-Vector simulator enforcing `AS-PATH` loop prevention, replacement of routes a neighbor no longer uses, and Gao-Rexford valley-free business policy ranking (`Customer > Peer > Provider`).

## Architecture

```mermaid
flowchart LR
    subgraph DV["Intra-Domain Distance Vector"]
        A["Router A"] --- B["Router B"]
        B -. "Link Failure (INF=16)" .- C["Router C"]
    end
    subgraph BGP["Inter-Domain BGP-4 (6-AS Topology)"]
        AS1["AS1 (Tier-1)"] ---|"peer"| AS2["AS2 (Tier-1)"]
        AS1 -->|"cust"| AS3["AS3"]
        AS2 -->|"cust"| AS4["AS4"]
        AS3 ---|"peer"| AS4
        AS3 -->|"cust"| AS5["AS5"]
        AS4 -->|"cust"| AS5
        AS5 -->|"cust"| AS6["AS6 (Origin 203.0.113.0/24)"]
    end
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Routing Protocol Convergence

| Protocol / Scenario | Rounds to Converge | Notes |
|---|---:|---|
| Naive Distance-Vector (`B--C` Failure) | 16 | Counts to `INF = 16` via mutual A/B bounce |
| Split-Horizon + Poison Reverse DV | 3 | Advertises `INF` back to next-hop neighbor |
| BGP-4 Path-Vector (6-AS Topology) | 4 | `9` cyclic `AS-PATH` updates dropped |

### Converged BGP Best Paths to `203.0.113.0/24`

| Autonomous System | Selected `AS-PATH` |
|---|---|
| `AS1` | `[1, 3, 5, 6]` |
| `AS2` | `[2, 4, 5, 6]` |
| `AS3` | `[3, 5, 6]` |
| `AS4` | `[4, 5, 6]` |
| `AS5` | `[5, 6]` |
| `AS6` | `[6]` |

## Visualizations

![Distance-Vector Link Failure: Count-to-Infinity vs. Poison Reverse](charts/dv_count_to_infinity.svg)

![Routing Convergence Rounds](charts/routing_convergence_rounds.svg)

## Key Takeaways

- **Poison Reverse** eliminates 2-node count-to-infinity oscillations, reducing failure convergence from `16` rounds to `3` rounds (`5.3x` faster).
- **BGP Path-Vector** prevents multi-hop routing loops deterministically (`9` loops dropped) while honoring economic local-preference policies (`Customer > Peer > Provider`).

## Verification

```bash
python3 Reports/network-routing-bgp-distance-vector/poc.py
python3 -m unittest discover -s Reports/network-routing-bgp-distance-vector -p "test_*.py"
```
