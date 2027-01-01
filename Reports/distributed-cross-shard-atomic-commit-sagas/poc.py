#!/usr/bin/env python3
"""Cross-Shard Atomic Commit (2PC) vs. Compensating Sagas vs. TCC Simulator.

Implements:
1. Multi-shard transactional ledger (6 shards, conservation invariant enforced).
2. Three cross-shard coordination protocols:
   - `TwoPhaseCommit (2PC)`: Exclusive locks held across Prepare/Commit RTTs;
     strict serializability (0 isolation anomalies) but severe lock-contention
     bottleneck under hot accounts.
   - `CompensatingSaga`: Local commit per shard without cross-shard locks;
     executes semantic compensation on downstream failure; high throughput under
     contention but exposes intermediate uncommitted states (dirty-read anomalies).
   - `TryConfirmCancel (TCC)`: Reserves funds in a pending hold during Try,
     eliminating double-spend anomalies while avoiding full exclusive shard locks.
3. Benchmarks throughput, P95 latency, isolation anomalies, and balance
   conservation across contention levels and injected downstream abort rates.
"""

from __future__ import annotations

import json
import random
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

SHARD_RTT_MS = 4.0
LOCAL_COMMIT_MS = 0.8


@dataclass
class Account:
    balance: int
    reserved: int = 0


@dataclass
class ShardedLedger:
    num_shards: int
    accounts_per_shard: int
    initial_balance: int = 10_000
    shards: List[Dict[int, Account]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.shards:
            self.shards = [
                {aid: Account(self.initial_balance) for aid in range(self.accounts_per_shard)}
                for _ in range(self.num_shards)
            ]

    def total_supply(self) -> int:
        return sum(acc.balance + acc.reserved for shard in self.shards for acc in shard.values())

    def total_reserved(self) -> int:
        return sum(acc.reserved for shard in self.shards for acc in shard.values())


@dataclass
class CrossShardTx:
    tx_id: int
    src_shard: int
    src_acc: int
    dst_shard: int
    dst_acc: int
    amount: int
    inject_dst_abort: bool


def generate_workload(
    num_txs: int,
    hot_ratio: float,
    abort_rate: float,
    num_shards: int = 6,
    accounts_per_shard: int = 20,
    seed: int = 42,
) -> List[CrossShardTx]:
    rng = random.Random(seed)
    txs: List[CrossShardTx] = []
    for i in range(num_txs):
        s1 = rng.randrange(num_shards)
        s2 = (s1 + rng.randrange(1, num_shards)) % num_shards
        if rng.random() < hot_ratio:
            a1 = 0  # Hot account on shard s1
            a2 = 0  # Hot account on shard s2
        else:
            a1 = rng.randrange(1, accounts_per_shard)
            a2 = rng.randrange(1, accounts_per_shard)
        txs.append(
            CrossShardTx(
                tx_id=i,
                src_shard=s1,
                src_acc=a1,
                dst_shard=s2,
                dst_acc=a2,
                amount=rng.randint(10, 80),
                inject_dst_abort=(rng.random() < abort_rate),
            )
        )
    return txs


def run_protocol(
    protocol: str,
    workload: List[CrossShardTx],
    num_shards: int = 6,
    accounts_per_shard: int = 20,
) -> Dict[str, float]:
    """Execute workload under 2PC, CompensatingSaga, or TCC and collect metrics."""
    ledger = ShardedLedger(num_shards=num_shards, accounts_per_shard=accounts_per_shard)
    initial_supply = ledger.total_supply()

    # Track per-key availability time (ms) for concurrency/contention modeling
    key_free_at: Dict[Tuple[int, int], float] = {}
    latencies: List[float] = []
    last_finish = 0.0
    committed = 0
    aborted = 0
    # Saga only: when the source account shows a debit whose transfer is not finished, and
    # when each account is used. 2PC keeps that account locked and TCC shows it as `reserved`.
    half_done: List[Tuple[Tuple[int, int], float, float, int]] = []
    accesses: Dict[Tuple[int, int], List[Tuple[float, int]]] = {}
    arrival_step_ms = 0.35

    for idx, tx in enumerate(workload):
        arrival = idx * arrival_step_ms
        src_key = (tx.src_shard, tx.src_acc)
        dst_key = (tx.dst_shard, tx.dst_acc)
        src_acc = ledger.shards[tx.src_shard][tx.src_acc]
        dst_acc = ledger.shards[tx.dst_shard][tx.dst_acc]

        if protocol == "2PC":
            # Exclusive lock on both keys held across Prepare RTT + Commit RTT
            lock_start = max(arrival, key_free_at.get(src_key, 0.0), key_free_at.get(dst_key, 0.0))
            exec_time = 2 * SHARD_RTT_MS + 2 * LOCAL_COMMIT_MS
            finish = lock_start + exec_time
            key_free_at[src_key] = finish
            key_free_at[dst_key] = finish

            if src_acc.balance >= tx.amount and not tx.inject_dst_abort:
                src_acc.balance -= tx.amount
                dst_acc.balance += tx.amount
                committed += 1
            else:
                aborted += 1
            latencies.append(finish - arrival)

        elif protocol == "Saga":
            # Step 1: Local debit on src_shard (short local lock only)
            s1_start = max(arrival, key_free_at.get(src_key, 0.0))
            s1_done = s1_start + LOCAL_COMMIT_MS
            accesses.setdefault(src_key, []).append((s1_start, idx))
            key_free_at[src_key] = s1_done

            if src_acc.balance < tx.amount:
                aborted += 1
                latencies.append(s1_done - arrival)
                last_finish = max(last_finish, s1_done)
                continue

            src_acc.balance -= tx.amount
            # Step 2: Local credit on dst_shard after 1 hop
            s2_arrival = s1_done + SHARD_RTT_MS * 0.5
            s2_start = max(s2_arrival, key_free_at.get(dst_key, 0.0))
            s2_done = s2_start + LOCAL_COMMIT_MS
            accesses.setdefault(dst_key, []).append((s2_start, idx))
            key_free_at[dst_key] = s2_done

            if tx.inject_dst_abort:
                # Downstream failure -> must compensate src_shard
                comp_done = s2_done + SHARD_RTT_MS * 0.5 + LOCAL_COMMIT_MS
                src_acc.balance += tx.amount
                aborted += 1
                half_done.append((src_key, s1_done, comp_done, idx))
                latencies.append(comp_done - arrival)
            else:
                half_done.append((src_key, s1_done, s2_done, idx))
                dst_acc.balance += tx.amount
                committed += 1
                latencies.append(s2_done - arrival)

        elif protocol == "TCC":
            # Try: non-blocking reservation on src (short local lock)
            t1_start = max(arrival, key_free_at.get(src_key, 0.0))
            t1_done = t1_start + LOCAL_COMMIT_MS
            key_free_at[src_key] = t1_done

            if src_acc.balance < tx.amount:
                aborted += 1
                latencies.append(t1_done - arrival)
                last_finish = max(last_finish, t1_done)
                continue

            src_acc.balance -= tx.amount
            src_acc.reserved += tx.amount

            # Confirm or Cancel across shards
            t2_arrival = t1_done + SHARD_RTT_MS * 0.5
            t2_start = max(t2_arrival, key_free_at.get(dst_key, 0.0))
            t2_done = t2_start + LOCAL_COMMIT_MS + SHARD_RTT_MS * 0.5
            key_free_at[dst_key] = t2_start + LOCAL_COMMIT_MS

            if tx.inject_dst_abort:
                # Cancel reservation cleanly
                src_acc.reserved -= tx.amount
                src_acc.balance += tx.amount
                aborted += 1
            else:
                src_acc.reserved -= tx.amount
                dst_acc.balance += tx.amount
                committed += 1
            latencies.append(t2_done - arrival)
        else:
            raise ValueError(f"Unknown protocol: {protocol}")
        last_finish = max(last_finish, arrival + latencies[-1])

    # Strict conservation invariant: total supply unchanged and no dangling reservations
    assert ledger.total_supply() == initial_supply, "Balance conservation violated!"
    assert ledger.total_reserved() == 0, "Dangling TCC reservation!"

    # A transfer is an anomaly when another transaction used the account while it was half done
    anomalies = sum(
        any(start <= at < end and other != idx for at, other in accesses[key])
        for key, start, end, idx in half_done
    )

    latencies.sort()
    makespan_s = max(last_finish, 1.0) / 1000.0
    tps = committed / makespan_s
    p95_ms = latencies[int(len(latencies) * 0.95)]
    return {
        "committed": float(committed),
        "aborted": float(aborted),
        "anomalies": float(anomalies),
        "tps": round(tps, 1),
        "p95_ms": round(p95_ms, 2),
        "conservation_ok": 1.0,
    }


def run_benchmark() -> Dict[str, object]:
    t0 = time.perf_counter()
    hot_ratios = [0.1, 0.3, 0.5, 0.7]
    contention_rows: List[Dict[str, object]] = []
    for hr in hot_ratios:
        wl = generate_workload(num_txs=400, hot_ratio=hr, abort_rate=0.15, seed=int(hr * 100) + 7)
        r_2pc = run_protocol("2PC", wl)
        r_saga = run_protocol("Saga", wl)
        r_tcc = run_protocol("TCC", wl)
        contention_rows.append(
            {
                "hot_pct": int(hr * 100),
                "tps_2pc": r_2pc["tps"],
                "tps_saga": r_saga["tps"],
                "tps_tcc": r_tcc["tps"],
                "p95_2pc_ms": r_2pc["p95_ms"],
                "p95_saga_ms": r_saga["p95_ms"],
                "p95_tcc_ms": r_tcc["p95_ms"],
                "anomalies_2pc": int(r_2pc["anomalies"]),
                "anomalies_saga": int(r_saga["anomalies"]),
                "anomalies_tcc": int(r_tcc["anomalies"]),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Cross-Shard Throughput vs. Hot-Key Contention (15% Downstream Abort)",
        subtitle="2PC lock holding collapses under contention; Saga & TCC sustain high throughput",
        x_labels=[f"{r['hot_pct']}% hot" for r in contention_rows],
        series=[
            ("2PC (Strict Locks)", [float(r["tps_2pc"]) for r in contention_rows]),
            ("Compensating Saga", [float(r["tps_saga"]) for r in contention_rows]),
            ("TCC (Reservation)", [float(r["tps_tcc"]) for r in contention_rows]),
        ],
        y_label="Committed Tx / sec",
        out_path=charts_dir / "protocol_throughput_contention.svg",
    )

    grouped_bar_chart(
        title="P95 Commit Latency by Protocol Across Contention Levels",
        subtitle="Milliseconds from arrival to final commit/compensation (400 cross-shard txs)",
        categories=[f"{r['hot_pct']}% hot" for r in contention_rows],
        series=[
            ("2PC P95 (ms)", [float(r["p95_2pc_ms"]) for r in contention_rows]),
            ("Saga P95 (ms)", [float(r["p95_saga_ms"]) for r in contention_rows]),
            ("TCC P95 (ms)", [float(r["p95_tcc_ms"]) for r in contention_rows]),
        ],
        y_label="P95 Latency (ms)",
        out_path=charts_dir / "protocol_latency_and_anomalies.svg",
    )

    return {
        "rows": contention_rows,
        "benchmark_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
