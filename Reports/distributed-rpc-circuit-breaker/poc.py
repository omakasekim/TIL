#!/usr/bin/env python3
"""Year 4 Module 03: Distributed RPC — Circuit Breaker, Exponential Backoff & Retry Storms.

Implements:
1. Downstream RPC Service simulator with load-dependent latency and brownout/outage
   failure injection (cascading overload when inbound RPS exceeds capacity).
2. Circuit Breaker state machine (CLOSED -> OPEN -> HALF_OPEN -> CLOSED) with
   sliding-window failure-rate threshold, cooldown timer, and probe admission.
3. Full-jitter exponential backoff and client-side retry budgets.
4. Benchmark comparing Naive Retries (retry storm) vs. Exponential Backoff vs.
   Circuit Breaker + Backoff across healthy, outage, and recovery phases.
"""

from __future__ import annotations

import json
import random
import sys
from collections import deque
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Deque, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


class CBState(Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


@dataclass
class CircuitBreaker:
    window_size: int = 20
    failure_threshold: float = 0.5
    cooldown_ticks: int = 12
    half_open_probes: int = 3
    state: CBState = CBState.CLOSED
    opened_at: int = -1
    probes_ok: int = 0
    probes_sent: int = 0
    history: Deque[bool] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.history is None:
            self.history = deque(maxlen=self.window_size)

    def allow_request(self, tick: int) -> bool:
        if self.state == CBState.CLOSED:
            return True
        if self.state == CBState.OPEN:
            if tick - self.opened_at >= self.cooldown_ticks:
                self.state = CBState.HALF_OPEN
                self.probes_ok = 0
                self.probes_sent = 1
                return True
            return False
        # HALF_OPEN: admit at most `half_open_probes` calls until their results are recorded
        if self.probes_sent < self.half_open_probes:
            self.probes_sent += 1
            return True
        return False

    def record(self, ok: bool, tick: int) -> None:
        if self.state == CBState.HALF_OPEN:
            if ok:
                self.probes_ok += 1
                if self.probes_ok >= self.half_open_probes:
                    self.state = CBState.CLOSED
                    self.history.clear()
            else:
                self.state = CBState.OPEN
                self.opened_at = tick
            return

        self.history.append(ok)
        if len(self.history) >= self.window_size:
            fail_rate = sum(1 for x in self.history if not x) / len(self.history)
            if fail_rate >= self.failure_threshold:
                self.state = CBState.OPEN
                self.opened_at = tick


class DownstreamService:
    """RPC server that suffers an outage [30, 55) and collapses if overloaded."""

    def __init__(self, capacity_per_tick: int = 18) -> None:
        self.capacity = capacity_per_tick

    def call(self, tick: int, current_load: int, rng: random.Random) -> Tuple[bool, float]:
        # Hard outage window
        if 30 <= tick < 55:
            return False, 250.0  # timeout latency (ms)
        # Overload collapse when retry storms overwhelm capacity
        if current_load > self.capacity:
            overload_ratio = (current_load - self.capacity) / max(self.capacity, 1)
            fail_prob = min(0.95, 0.25 + overload_ratio * 0.6)
            if rng.random() < fail_prob:
                return False, 180.0 + overload_ratio * 100.0
            return True, 60.0 + overload_ratio * 80.0
        # Healthy operation with 2% transient error
        if rng.random() < 0.02:
            return False, 45.0
        return True, 12.0 + rng.uniform(0.0, 6.0)


def simulate_rpc(policy: str, ticks: int = 100, base_rps: int = 12, seed: int = 42) -> Dict[str, object]:
    """Simulate RPC traffic across healthy, outage, and recovery phases."""
    rng = random.Random(seed)
    svc = DownstreamService(capacity_per_tick=18)
    cb = CircuitBreaker(window_size=15, failure_threshold=0.5, cooldown_ticks=10, half_open_probes=3)

    total_requests = 0
    succeeded = 0
    failed = 0
    shed_fast = 0
    total_backend_calls = 0
    latencies: List[float] = []
    backend_load_series: List[float] = []
    pending_retries: Dict[int, List[int]] = {}  # tick -> list of remaining attempts

    for tick in range(ticks):
        # Incoming fresh requests + scheduled retries
        fresh = [3] * base_rps  # up to 3 attempts
        scheduled = pending_retries.pop(tick, [])
        wave = fresh + scheduled
        load_this_tick = 0

        for attempts_left in wave:
            if attempts_left == 3:
                total_requests += 1
            if policy == "circuit_breaker" and not cb.allow_request(tick):
                shed_fast += 1
                failed += 1
                latencies.append(1.0)  # fast-fail local rejection
                continue

            load_this_tick += 1
            total_backend_calls += 1
            ok, lat = svc.call(tick, load_this_tick, rng)
            if policy == "circuit_breaker":
                cb.record(ok, tick)

            if ok:
                succeeded += 1
                latencies.append(lat)
            elif attempts_left > 1:
                if policy == "naive_retry":
                    # Immediate retry in the same/next tick -> retry storm
                    pending_retries.setdefault(tick + 1, []).append(attempts_left - 1)
                else:
                    # Full-jitter exponential backoff
                    attempt_num = 4 - attempts_left
                    delay = rng.randint(1, min(16, 2 ** attempt_num))
                    pending_retries.setdefault(tick + delay, []).append(attempts_left - 1)
            else:
                failed += 1
                latencies.append(lat)

        backend_load_series.append(float(load_this_tick))

    latencies.sort()
    p50 = latencies[int(0.50 * (len(latencies) - 1))] if latencies else 0.0
    p95 = latencies[int(0.95 * (len(latencies) - 1))] if latencies else 0.0
    goodput_pct = (succeeded / max(total_requests, 1)) * 100.0
    return {
        "policy": policy,
        "total_requests": total_requests,
        "succeeded": succeeded,
        "failed": failed,
        "shed_fast": shed_fast,
        "backend_calls": total_backend_calls,
        "outage_backend_calls": int(sum(backend_load_series[30:55])),
        "goodput_pct": round(goodput_pct, 2),
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "load_series": backend_load_series,
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    r_naive = simulate_rpc("naive_retry", ticks=100, base_rps=12, seed=42)
    r_backoff = simulate_rpc("jitter_backoff", ticks=100, base_rps=12, seed=42)
    r_cb = simulate_rpc("circuit_breaker", ticks=100, base_rps=12, seed=42)

    grouped_bar_chart(
        title="RPC Resilience Policies: Backend Calls & p95 Latency",
        subtitle="100 ticks (12 RPS), downstream outage during ticks 30–54; CB prevents retry storms",
        categories=["Naive Retry", "Jittered Backoff", "Circuit Breaker + Backoff"],
        series=[
            ("Backend Calls (x10)", [float(r_naive["backend_calls"]) / 10.0, float(r_backoff["backend_calls"]) / 10.0, float(r_cb["backend_calls"]) / 10.0]),
            ("p95 Latency (ms)", [float(r_naive["p95_ms"]), float(r_backoff["p95_ms"]), float(r_cb["p95_ms"])]),
        ],
        y_label="Magnitude (lower is better)",
        out_path=out_dir / "rpc_resilience_summary.svg",
    )

    # Sample every 10 ticks for a clean timeline
    sample_ticks = list(range(0, 100, 10))
    line_chart(
        title="Backend Request Load Across Outage (Ticks 30–54) & Recovery",
        subtitle="Circuit Breaker sheds load during outage and recovers cleanly without overload collapse",
        x_labels=[f"t={t}" for t in sample_ticks],
        series=[
            ("Naive Retry Load", [r_naive["load_series"][t] for t in sample_ticks]),  # type: ignore[index]
            ("Jittered Backoff Load", [r_backoff["load_series"][t] for t in sample_ticks]),  # type: ignore[index]
            ("Circuit Breaker Load", [r_cb["load_series"][t] for t in sample_ticks]),  # type: ignore[index]
        ],
        y_label="Backend Calls / Tick",
        out_path=out_dir / "backend_load_timeline.svg",
    )

    summary = {}
    for name, res in [("naive_retry", r_naive), ("jitter_backoff", r_backoff), ("circuit_breaker", r_cb)]:
        summary[name] = {k: v for k, v in res.items() if k != "load_series"}
    return summary


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
