#!/usr/bin/env python3
"""Masters-Y1 Module 14: QUIC 0-RTT Handshake & Head-of-Line (HoL) Blocking Elimination.

Implements a discrete-event packet-loss transport simulator comparing:
1. Handshake + First-Byte Latency:
   - TCP + TLS 1.2 (3 RTTs before app data)
   - TCP + TLS 1.3 (2 RTTs before app data)
   - QUIC 1-RTT (combined transport + TLS 1.3 handshake)
   - QUIC 0-RTT (resumed session sends encrypted app data on first flight)
2. Head-of-Line (HoL) Blocking under Packet Loss:
   - HTTP/2 over TCP: single ordered byte stream stalls ALL multiplexed streams
     until a lost packet is retransmitted (1+ RTT stall).
   - HTTP/3 over QUIC: independent per-stream frame ordering isolates loss to
     the affected stream alone.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


def handshake_first_byte_ms(rtt_ms: float) -> Dict[str, float]:
    """Compute time to first application response byte (TTFB) for each transport."""
    # RTTs before client sends HTTP request + 1 RTT for server response:
    # TCP+TLS1.2: 1 (TCP) + 2 (TLS1.2) + 1 (HTTP) = 4 RTT
    # TCP+TLS1.3: 1 (TCP) + 1 (TLS1.3) + 1 (HTTP) = 3 RTT
    # QUIC 1-RTT: 1 (QUIC+TLS1.3) + 1 (HTTP)      = 2 RTT
    # QUIC 0-RTT: 0 (Early Data)  + 1 (HTTP)      = 1 RTT
    return {
        "tcp_tls12_ms": round(4.0 * rtt_ms, 1),
        "tcp_tls13_ms": round(3.0 * rtt_ms, 1),
        "quic_1rtt_ms": round(2.0 * rtt_ms, 1),
        "quic_0rtt_ms": round(1.0 * rtt_ms, 1),
    }


def simulate_multiplexed_streams(
    loss_rate: float,
    num_streams: int = 4,
    packets_per_stream: int = 20,
    rtt_ms: float = 50.0,
    trials: int = 60,
    seed: int = 42,
) -> Dict[str, float]:
    """Simulate 4 concurrent streams interleaved round-robin over TCP vs. QUIC.

    Each packet is spaced by `pacing_ms`. If a packet is lost, its retransmission
    arrives `1 RTT` later (and can recursively suffer loss with `loss_rate`).
    - TCP delivers packet k to the application only after ALL packets 0..k arrive.
    - QUIC delivers packet (s, j) to stream s once packets (s, 0..j) arrive.
    """
    rng = random.Random(seed)
    pacing_ms = 1.0
    tcp_stream_times: List[float] = []
    quic_stream_times: List[float] = []

    total_pkts = num_streams * packets_per_stream

    for _ in range(trials):
        # Generate arrival times for each interleaved packet idx -> (stream, seq)
        arrivals: List[float] = []
        for idx in range(total_pkts):
            t_arrive = idx * pacing_ms + rtt_ms / 2.0
            while rng.random() < loss_rate:
                t_arrive += rtt_ms
            arrivals.append(t_arrive)

        # TCP: global in-order delivery barrier (HoL blocking across streams)
        tcp_delivered = [0.0] * total_pkts
        running_max = 0.0
        for idx, t in enumerate(arrivals):
            if t > running_max:
                running_max = t
            tcp_delivered[idx] = running_max

        # Stream completion time under TCP = delivery time of its last packet
        for s in range(num_streams):
            last_idx = (packets_per_stream - 1) * num_streams + s
            tcp_stream_times.append(tcp_delivered[last_idx])

        # QUIC: independent per-stream in-order delivery (zero cross-stream HoL)
        for s in range(num_streams):
            s_max = 0.0
            for seq in range(packets_per_stream):
                idx = seq * num_streams + s
                if arrivals[idx] > s_max:
                    s_max = arrivals[idx]
            quic_stream_times.append(s_max)

    tcp_mean = round(sum(tcp_stream_times) / len(tcp_stream_times), 2)
    quic_mean = round(sum(quic_stream_times) / len(quic_stream_times), 2)
    return {
        "tcp_http2_ms": tcp_mean,
        "quic_http3_ms": quic_mean,
        "hol_reduction_pct": round((1.0 - quic_mean / max(tcp_mean, 1e-6)) * 100.0, 2),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    rtts = [20.0, 50.0, 100.0]
    t12, t13, q1, q0 = [], [], [], []
    hs_table: Dict[str, Dict[str, float]] = {}
    for rtt in rtts:
        res = handshake_first_byte_ms(rtt)
        t12.append(res["tcp_tls12_ms"])
        t13.append(res["tcp_tls13_ms"])
        q1.append(res["quic_1rtt_ms"])
        q0.append(res["quic_0rtt_ms"])
        hs_table[f"{int(rtt)}ms_rtt"] = res

    grouped_bar_chart(
        title="Connection Setup + First Response Latency (TTFB)",
        subtitle="QUIC 0-RTT cuts initial response latency by 67% vs. TCP+TLS 1.3 and 75% vs. TLS 1.2",
        categories=[f"{int(r)} ms RTT" for r in rtts],
        series=[
            ("TCP + TLS 1.2", t12),
            ("TCP + TLS 1.3", t13),
            ("QUIC 1-RTT", q1),
            ("QUIC 0-RTT", q0),
        ],
        y_label="Time to First Byte (ms)",
        out_path=out_dir / "quic_handshake_latency.svg",
    )

    losses = [0.0, 0.01, 0.03, 0.05]
    tcp_vals, quic_vals = [], []
    hol_table: Dict[str, Dict[str, float]] = {}
    for lr in losses:
        res = simulate_multiplexed_streams(loss_rate=lr, num_streams=4, packets_per_stream=20, rtt_ms=50.0, trials=80, seed=42)
        tcp_vals.append(res["tcp_http2_ms"])
        quic_vals.append(res["quic_http3_ms"])
        hol_table[f"loss_{int(lr * 100)}pct"] = res

    line_chart(
        title="Head-of-Line Blocking Under Packet Loss (4 Multiplexed Streams, 50ms RTT)",
        subtitle="QUIC isolates packet loss per stream; TCP stalls all streams on any single drop",
        x_labels=[f"{int(lr * 100)}% Loss" for lr in losses],
        series=[
            ("HTTP/2 over TCP (ms)", tcp_vals),
            ("HTTP/3 over QUIC (ms)", quic_vals),
        ],
        y_label="Mean Stream Completion (ms)",
        out_path=out_dir / "quic_hol_blocking.svg",
    )

    return {"handshake_ttfb": hs_table, "hol_blocking": hol_table}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
