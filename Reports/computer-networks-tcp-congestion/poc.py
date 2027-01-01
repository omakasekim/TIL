#!/usr/bin/env python3
"""Year 3-4 Module 03: Computer Networks — TCP Congestion Control (Reno vs. CUBIC vs. BBR) & OSPF.

Implements:
1. Bottleneck Link Discrete-RTT Simulator (BDP = 50 pkts, Buffer = 80 pkts, Base RTT = 20ms)
   comparing TCP Reno (AIMD), TCP CUBIC (cubic window growth), and BBR (BtlBw * RTprop pacing)
   on link utilization, packet loss, and queueing delay (bufferbloat).
2. OSPF Link-State Shortest Path (Dijkstra) router table computation & convergence verification.
"""

from __future__ import annotations

import heapq
import json
import sys
from collections import deque
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


def simulate_tcp(algo: str, rounds: int = 120, bdp: float = 50.0, buf_cap: float = 80.0, base_rtt_ms: float = 20.0) -> Dict[str, object]:
    """Simulate cwnd, queue occupancy, throughput utilization, and loss over `rounds` RTTs."""
    assert algo in {"reno", "cubic", "bbr"}
    cwnd = 4.0
    ssthresh = 64.0
    w_max = 60.0
    t_since_loss = 0
    total_delivered = 0.0
    total_dropped = 0.0
    queue_delays: List[float] = []
    cwnd_trace: List[float] = []
    # BBR state: it knows only what it measures, never `bdp` or `buf_cap`
    rate_samples: deque[float] = deque(maxlen=10)  # packets/ms over the last 10 RTTs
    rt_prop_ms = float("inf")
    full_bw = 0.0
    plateau_rounds = 0
    probe_round = 0

    for _ in range(rounds):
        in_flight = cwnd
        delivered = min(in_flight, bdp)
        excess = max(0.0, in_flight - bdp)
        queue_occ = min(excess, buf_cap)
        dropped = max(0.0, excess - buf_cap)

        total_delivered += delivered
        total_dropped += dropped
        q_delay_ms = (queue_occ / bdp) * base_rtt_ms
        queue_delays.append(q_delay_ms)
        cwnd_trace.append(round(cwnd, 2))

        if algo == "reno":
            if dropped > 0:
                ssthresh = max(2.0, cwnd / 2.0)
                cwnd = ssthresh
            elif cwnd < ssthresh:
                cwnd = min(ssthresh, cwnd * 2.0)
            else:
                cwnd += 1.0
        elif algo == "cubic":
            if dropped > 0:
                w_max = cwnd
                cwnd = max(2.0, cwnd * 0.7)
                t_since_loss = 0
            else:
                t_since_loss += 1
                k = ((w_max * 0.3) / 0.4) ** (1.0 / 3.0)
                target = 0.4 * ((t_since_loss - k) ** 3) + w_max
                cwnd = max(cwnd + 0.5, target)
        else:
            # BBR: BtlBw = best recent delivery rate, RTprop = lowest RTT seen, window = gain * BtlBw * RTprop
            rate_samples.append(delivered / base_rtt_ms)
            rt_prop_ms = min(rt_prop_ms, base_rtt_ms + q_delay_ms)
            btl_bw = max(rate_samples)
            if plateau_rounds < 3:
                # Startup: double each RTT until the rate has grown by less than 25% three times
                if btl_bw >= full_bw * 1.25:
                    full_bw = btl_bw
                    plateau_rounds = 0
                else:
                    plateau_rounds += 1
                gain = 2.0 if plateau_rounds < 3 else 1.0
            else:
                gain = 1.25 if (probe_round % 8 == 0) else (0.75 if (probe_round % 8 == 1) else 1.0)
                probe_round += 1
            cwnd = max(4.0, btl_bw * rt_prop_ms * gain)

    utilization_pct = round(total_delivered / (rounds * bdp) * 100.0, 2)
    avg_q_delay_ms = round(sum(queue_delays) / len(queue_delays), 2)
    loss_pct = round(total_dropped / max(total_delivered + total_dropped, 1.0) * 100.0, 2)
    return {
        "algo": algo,
        "utilization_pct": utilization_pct,
        "avg_queue_delay_ms": avg_q_delay_ms,
        "loss_pct": loss_pct,
        "cwnd_sampled": [cwnd_trace[i] for i in range(0, rounds, 12)],
    }


def ospf_dijkstra(graph: Dict[str, List[Tuple[str, int]]], src: str) -> Dict[str, int]:
    dist: Dict[str, int] = {src: 0}
    pq: List[Tuple[int, str]] = [(0, src)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, 10**9):
            continue
        for v, w in graph.get(u, []):
            nd = d + w
            if nd < dist.get(v, 10**9):
                dist[v] = nd
                heapq.heappush(pq, (nd, v))
    return dist


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    r_reno = simulate_tcp("reno")
    r_cubic = simulate_tcp("cubic")
    r_bbr = simulate_tcp("bbr")

    line_chart(
        title="TCP Congestion Window (cwnd) Dynamics: Reno vs. CUBIC vs. BBR",
        subtitle="BDP = 50 pkts, Buffer = 80 pkts: Reno/CUBIC fill buffers to drop; BBR paces near BDP",
        x_labels=[f"R{i}" for i in range(0, 120, 12)],
        series=[
            ("TCP Reno (AIMD)", r_reno["cwnd_sampled"]),
            ("TCP CUBIC", r_cubic["cwnd_sampled"]),
            ("TCP BBR", r_bbr["cwnd_sampled"]),
        ],
        y_label="Congestion Window (packets)",
        out_path=out_dir / "tcp_cwnd_evolution.svg",
    )

    grouped_bar_chart(
        title="Throughput Utilization vs. Bufferbloat Queueing Delay",
        subtitle=f"BBR sustains {r_bbr['utilization_pct']}% link utilization with {r_reno['avg_queue_delay_ms'] / r_bbr['avg_queue_delay_ms']:.0f}x less queueing delay than Reno",
        categories=["TCP Reno", "TCP CUBIC", "TCP BBR"],
        series=[
            ("Link Utilization (%)", [r_reno["utilization_pct"], r_cubic["utilization_pct"], r_bbr["utilization_pct"]]),
            ("Avg Queue Delay (ms)", [r_reno["avg_queue_delay_ms"], r_cubic["avg_queue_delay_ms"], r_bbr["avg_queue_delay_ms"]]),
        ],
        y_label="Percent (%) / Delay (ms)",
        out_path=out_dir / "tcp_throughput_vs_bufferbloat.svg",
    )

    topo = {
        "R1": [("R2", 10), ("R3", 3)],
        "R2": [("R1", 10), ("R4", 2)],
        "R3": [("R1", 3), ("R2", 4), ("R4", 8)],
        "R4": [("R2", 2), ("R3", 8)],
    }
    ospf = ospf_dijkstra(topo, "R1")
    return {"tcp": {"reno": r_reno, "cubic": r_cubic, "bbr": r_bbr}, "ospf_from_R1": ospf}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
