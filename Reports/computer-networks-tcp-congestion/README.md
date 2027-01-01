# Computer Networks: TCP Congestion Control & OSPF Routing

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

End-to-end congestion control governs how transport flows share bottleneck bandwidth without inducing excessive queueing delay (bufferbloat). This module simulates a discrete-RTT bottleneck link (`BDP = 50 pkts`, `Buffer = 80 pkts`, `Base RTT = 20 ms`) comparing loss-based TCP Reno (AIMD), TCP CUBIC (cubic window growth), and model-based TCP BBR (`BtlBw * RTprop` pacing), alongside OSPF link-state shortest-path routing via Dijkstra's algorithm.

## Architecture

```mermaid
flowchart LR
    Sender["TCP Sender (Reno / CUBIC / BBR)"] -->|"cwnd in-flight pkts"| Queue["Bottleneck Queue (80 pkts)"]
    Queue -->|"BDP = 50 pkts/RTT"| Link["Bottleneck Link (20ms Base RTT)"]
    Link --> Receiver["Receiver"]
    Receiver -->|"ACKs / Loss Signal"| Sender
```

## Simulation Results

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Bottleneck Link Congestion Control (120 RTTs, BDP = 50 pkts, Buffer = 80 pkts)

| Algorithm | Link Utilization (%) | Avg Queueing Delay (ms) | Packet Loss (%) |
|---|---:|---:|---:|
| TCP Reno (AIMD) | 97.67% | 17.00 | 0.02% |
| TCP CUBIC | 99.23% | 25.36 | 1.06% |
| TCP BBR | 94.75% | 1.13 | 0.00% |

### OSPF Link-State Shortest Paths from `R1`

| Destination Router | Shortest Path Cost |
|---|---:|
| `R1` | 0 |
| `R2` | 7 |
| `R3` | 3 |
| `R4` | 9 |

## Visualizations

![TCP Congestion Window Dynamics](charts/tcp_cwnd_evolution.svg)

![Throughput Utilization vs. Bufferbloat Queueing Delay](charts/tcp_throughput_vs_bufferbloat.svg)

## Key Takeaways

- **Loss-based CC (Reno, CUBIC)** intentionally fills the bottleneck buffer until tail-drop occurs, causing `17.0–25.4 ms` of standing queueing delay (bufferbloat).
- **TCP BBR** estimates `BtlBw` and `RTprop` from its own delivery rate and RTT samples. It doubles its rate until the estimate stops growing, then paces near `0.75x–1.25x BDP`, sustaining `94.75%` utilization with `0.00%` loss and only `1.13 ms` average queueing delay (15x lower than Reno).
- **OSPF Dijkstra** converges deterministically on the minimum-cost forwarding tree (`R1 -> R3 -> R2 -> R4` with total cost `9`).

## Verification

```bash
python3 Reports/computer-networks-tcp-congestion/poc.py
python3 -m unittest discover -s Reports/computer-networks-tcp-congestion -p "test_*.py"
```
