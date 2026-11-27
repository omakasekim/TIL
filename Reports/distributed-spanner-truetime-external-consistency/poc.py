#!/usr/bin/env python3
"""Master's Year 2: Distributed Systems — Spanner TrueTime & External Consistency.

Implements:
1. TrueTime Clock Model: each node has physical clock drift bounded by [-eps, +eps]
   and exposes TT.now() -> [earliest, latest] containing true wall-clock time.
2. External Consistency (Strict Serializability) via Commit-Wait:
   A write transaction assigned timestamp s = TT.now().latest waits until
   TT.after(s) (i.e., TT.now().earliest > s) before releasing locks and
   returning to the client. Guarantees that if T2 starts in real time after T1
   commits, then s(T1) < s(T2).
3. Lock-Free Snapshot Read-Only Transactions on an MVCC store at t_read.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class TTInterval:
    earliest: float
    latest: float


class TrueTimeNode:
    """Node with bounded physical clock offset in [-epsilon_ms, +epsilon_ms]."""

    def __init__(self, node_id: int, clock_offset_ms: float, epsilon_ms: float) -> None:
        self.node_id = node_id
        self.clock_offset_ms = clock_offset_ms
        self.epsilon_ms = epsilon_ms

    def local_clock(self, true_time_ms: float) -> float:
        return true_time_ms + self.clock_offset_ms

    def tt_now(self, true_time_ms: float) -> TTInterval:
        local = self.local_clock(true_time_ms)
        return TTInterval(earliest=local - self.epsilon_ms, latest=local + self.epsilon_ms)


class MVCCStore:
    """Multi-version key-value store supporting lock-free snapshot reads."""

    def __init__(self) -> None:
        self.versions: Dict[str, List[Tuple[float, str]]] = {}

    def commit_write(self, key: str, value: str, ts: float) -> None:
        self.versions.setdefault(key, []).append((ts, value))
        self.versions[key].sort(key=lambda item: item[0])

    def snapshot_read(self, key: str, read_ts: float) -> str | None:
        """Return latest version with version_ts <= read_ts without acquiring locks."""
        history = self.versions.get(key, [])
        result: str | None = None
        for v_ts, val in history:
            if v_ts <= read_ts:
                result = val
            else:
                break
        return result


def simulate_external_consistency(
    epsilon_ms: float,
    num_tx_pairs: int = 500,
    use_commit_wait: bool = True,
    seed: int = 42,
) -> Dict[str, float]:
    """Simulate real-time causally ordered transaction pairs (T1 -> T2) across shards."""
    rng = random.Random(seed)
    # 5 geographically distributed shards with bounded clock offsets in [-eps, +eps]
    nodes = [
        TrueTimeNode(i, clock_offset_ms=rng.uniform(-epsilon_ms, epsilon_ms), epsilon_ms=epsilon_ms)
        for i in range(5)
    ]
    store = MVCCStore()
    violations = 0
    total_commit_wait_ms = 0.0
    true_time = 1000.0

    for step in range(num_tx_pairs):
        n1, n2 = rng.sample(nodes, 2)
        # T1 executes and picks commit timestamp s1
        if use_commit_wait:
            tt1 = n1.tt_now(true_time)
            s1 = tt1.latest
            # Wait until true_time advances so n1.tt_now(t).earliest > s1
            # Earliest = (t + offset1) - eps > s1  =>  t > s1 + eps - offset1
            target_t = s1 + n1.epsilon_ms - n1.clock_offset_ms + 0.001
            wait_ms = max(0.0, target_t - true_time)
            true_time += wait_ms
            total_commit_wait_ms += wait_ms
        else:
            s1 = n1.local_clock(true_time)

        store.commit_write("account_x", f"v{step}", s1)

        # Client immediately invokes T2 on shard n2 in real time after T1 returns
        true_time += 0.2  # 0.2 ms network hop from client to shard n2
        if use_commit_wait:
            s2 = n2.tt_now(true_time).latest
        else:
            s2 = n2.local_clock(true_time)

        # External consistency requires s2 > s1 and snapshot read at s2 sees T1's write
        observed = store.snapshot_read("account_x", s2)
        if s2 <= s1 or observed != f"v{step}":
            violations += 1

        true_time += 5.0

    return {
        "epsilon_ms": epsilon_ms,
        "violations": float(violations),
        "violation_rate_pct": round(violations / num_tx_pairs * 100.0, 2),
        "avg_commit_wait_ms": round(total_commit_wait_ms / num_tx_pairs, 2),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    epsilons = [1.0, 3.0, 5.0, 7.0, 10.0]
    naive_res = [simulate_external_consistency(e, use_commit_wait=False, seed=42) for e in epsilons]
    tt_res = [simulate_external_consistency(e, use_commit_wait=True, seed=42) for e in epsilons]

    grouped_bar_chart(
        title="External Consistency Violations: Local Clocks vs. TrueTime Commit-Wait",
        subtitle="500 real-time ordered cross-shard pairs (T1 -> T2): Commit-Wait achieves 0% violations",
        categories=[f"eps={int(e)}ms" for e in epsilons],
        series=[
            ("Naive Local Clock (%)", [r["violation_rate_pct"] for r in naive_res]),
            ("TrueTime Commit-Wait (%)", [r["violation_rate_pct"] for r in tt_res]),
        ],
        y_label="Linearizability Violation Rate (%)",
        out_path=out_dir / "external_consistency_violations.svg",
    )

    line_chart(
        title="TrueTime Commit-Wait Latency Overhead vs. Clock Uncertainty (epsilon)",
        subtitle="Expected commit wait scales linearly as ~2*epsilon (GPS + atomic clocks keep eps ~1-7 ms)",
        x_labels=[f"{int(e)} ms" for e in epsilons],
        series=[
            ("Measured Avg Commit-Wait (ms)", [r["avg_commit_wait_ms"] for r in tt_res]),
            ("Theoretical 2*eps Bound (ms)", [2.0 * e for e in epsilons]),
        ],
        y_label="Commit-Wait Latency (ms)",
        out_path=out_dir / "truetime_commit_wait_latency.svg",
    )

    return {"naive": naive_res, "truetime": tt_res}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
