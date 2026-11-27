# Graph Algorithms: Max-Flow (Edmonds-Karp vs. Dinic's) & Min-Cut Duality

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Maximum flow and minimum $s$-$t$ cut problems underpin network routing, bipartite matching, and image segmentation. This module implements both Edmonds-Karp ($O(V E^2)$ shortest augmenting path) and Dinic's algorithm ($O(V^2 E)$ level-graph with current-arc blocking flow) on residual adjacency lists, along with residual-reachability Min-Cut extraction verifying exact Ford-Fulkerson Max-Flow == Min-Cut duality across layered networks.

## Architecture

```mermaid
flowchart LR
    Net["Directed Capacitated Graph (s -> t)"] --> EK["Edmonds-Karp: Single-Path BFS Augmentation"]
    Net --> Dinic["Dinic's: BFS Level Graph + DFS Blocking Flow"]
    Dinic --> Res["Final Residual Graph"]
    Res --> Cut["BFS from s -> Min-Cut (S, T) Capacity == Max-Flow"]
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Layered Network Scaling (Exact Max-Flow == Min-Cut Verified on All Graphs)

| Vertices ($V$) | Edmonds-Karp Time (ms) | Dinic Time (ms) | Edmonds-Karp BFS Calls | Dinic Level Phases | Speedup |
|---:|---:|---:|---:|---:|---:|
| 26 | 0.186 | 0.054 | 24 | 2 | 3.4x |
| 50 | 0.439 | 0.084 | 43 | 2 | 5.2x |
| 82 | 1.374 | 0.203 | 84 | 2 | 6.8x |
| 122 | 2.559 | 0.339 | 98 | 2 | 7.5x |

## Visualizations

![Max-Flow Runtime Scaling: Edmonds-Karp vs. Dinic's Algorithm](charts/maxflow_runtime_scaling.svg)

![BFS Calls Required on Largest Layered Network](charts/maxflow_bfs_phases.svg)

## Key Takeaways

- **Dinic's Algorithm** saturates an entire shortest-path level graph in a single blocking-flow phase (`2` phases vs. `98` BFS runs for Edmonds-Karp at `V=122`), achieving a `7.5x` wall-clock speedup.
- **Max-Flow Min-Cut Duality** holds identically across every benchmarked network: the capacity of edges crossing from the residual $s$-reachable set $S$ to $V \setminus S$ equals the exact maximum flow.

## Verification

```bash
python3 Reports/graph-algorithms-maxflow-mincut/poc.py
python3 -m unittest discover -s Reports/graph-algorithms-maxflow-mincut -p "test_*.py"
```
