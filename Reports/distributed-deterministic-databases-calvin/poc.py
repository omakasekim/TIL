#!/usr/bin/env python3
"""Distributed Deterministic Databases: Calvin Sequencer vs. 2PL + 2PC.

Implements:
1. Calvin Deterministic Execution Engine (Thomson et al., SIGMOD 2012):
   - Sequencer assigns a total deterministic order to cross-shard transactions per epoch.
   - Deterministic Lock Manager grants locks strictly in log order (0 deadlocks, 0 2PC RTTs).
   - Independent replicas execute the same log to bit-for-bit identical shard states.
2. Classic 2PL + 2PC (no-wait Two-Phase Locking: a lock conflict aborts and retries, + 2PC):
   - Requires extra Prepare + Commit network round-trips across participating shards
   - Suffers escalating contention aborts under skewed hotspot workloads.
3. Benchmark across hotspot skew fractions (0%..80%) measuring abort rate and
   cross-shard network RTTs per committed transaction.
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


@dataclass(frozen=True)
class TransferTxn:
    tx_id: int
    src_key: int
    dst_key: int
    amount: int


def generate_workload(n_txns: int, n_keys: int, hotspot_prob: float, rng: random.Random) -> List[TransferTxn]:
    txns: List[TransferTxn] = []
    for i in range(n_txns):
        if rng.random() < hotspot_prob:
            src = rng.randrange(min(4, n_keys))  # 4 hot keys
        else:
            src = rng.randrange(n_keys)
        dst = rng.randrange(n_keys)
        while dst == src:
            dst = rng.randrange(n_keys)
        txns.append(TransferTxn(i, src, dst, rng.randint(1, 5)))
    return txns


def execute_calvin(
    txns: List[TransferTxn],
    n_keys: int,
    n_shards: int,
    init_balance: int = 10_000,
) -> Tuple[Dict[int, int], int, float]:
    """Run Calvin deterministic sequencer + ordered lock manager.

    Returns (final_state, aborts, avg_rtts_per_commit).
    In Calvin, once sequenced in the epoch log, locks are granted in exact log order:
    0 deadlocks, 0 lock-conflict aborts, and cross-shard reads/writes need 1 RTT (no 2PC).
    """
    state = {k: init_balance for k in range(n_keys)}
    total_rtts = 0
    for tx in txns:
        # Deterministic ordered execution
        if state[tx.src_key] >= tx.amount:
            state[tx.src_key] -= tx.amount
            state[tx.dst_key] += tx.amount
        src_shard = tx.src_key % n_shards
        dst_shard = tx.dst_key % n_shards
        # 1 RTT for deterministic remote read forwarding if cross-shard, 0 if local
        total_rtts += 1 if src_shard != dst_shard else 0
    return state, 0, total_rtts / max(1, len(txns))


def execute_2pl_2pc(
    txns: List[TransferTxn],
    n_keys: int,
    n_shards: int,
    concurrency_window: int = 8,
    init_balance: int = 10_000,
) -> Tuple[Dict[int, int], int, float]:
    """Simulate concurrent 2PL + 2PC in waves of `concurrency_window` transactions.

    Transactions acquiring locks on already-locked keys abort (no-wait 2PL) and retry in the next wave.
    Every cross-shard commit incurs 2PC overhead (1 RTT lock/exec + 2 RTTs prepare/commit = 3 RTTs).
    """
    state = {k: init_balance for k in range(n_keys)}
    aborts = 0
    committed = 0
    total_rtts = 0
    pending = list(txns)

    while pending:
        batch = pending[:concurrency_window]
        retry: List[TransferTxn] = []
        locked: set[int] = set()
        for tx in batch:
            src_shard = tx.src_key % n_shards
            dst_shard = tx.dst_key % n_shards
            is_cross = src_shard != dst_shard
            if tx.src_key in locked or tx.dst_key in locked:
                aborts += 1
                # Aborted tx still spent 1 RTT trying to acquire remote locks
                total_rtts += 1 if is_cross else 0
                retry.append(tx)
                continue
            locked.add(tx.src_key)
            locked.add(tx.dst_key)
            if state[tx.src_key] >= tx.amount:
                state[tx.src_key] -= tx.amount
                state[tx.dst_key] += tx.amount
            committed += 1
            # 2PL + 2PC: 1 exec RTT + 2PC prepare & commit (2 extra RTTs) for cross-shard txns
            total_rtts += 3 if is_cross else 0
        # The first transaction of a wave always commits, so the list shrinks every time
        pending = retry + pending[concurrency_window:]

    return state, aborts, total_rtts / max(1, committed)


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    skews = [0.0, 0.2, 0.4, 0.6, 0.8]
    calvin_abort_rates: List[float] = []
    twopl_abort_rates: List[float] = []
    calvin_rtts: List[float] = []
    twopl_rtts: List[float] = []
    bench: Dict[str, Dict[str, float]] = {}

    n_txns = 400
    n_keys = 64
    n_shards = 4

    for skew in skews:
        rng = random.Random(2026 + int(skew * 100))
        workload = generate_workload(n_txns, n_keys, skew, rng)

        # Verify replica determinism in Calvin (two independent executions match bit-for-bit)
        st_r1, ab_c, rtt_c = execute_calvin(workload, n_keys, n_shards)
        st_r2, _, _ = execute_calvin(workload, n_keys, n_shards)
        assert st_r1 == st_r2
        assert sum(st_r1.values()) == n_keys * 10_000

        st_2pl, ab_2pl, rtt_2pl = execute_2pl_2pc(workload, n_keys, n_shards)
        # Balances never run out here, so the order does not matter and both end in the same state
        assert st_2pl == st_r1

        c_ab_pct = round(100.0 * ab_c / n_txns, 1)
        t_ab_pct = round(100.0 * ab_2pl / (n_txns + ab_2pl), 1)  # share of attempts
        calvin_abort_rates.append(c_ab_pct)
        twopl_abort_rates.append(t_ab_pct)
        calvin_rtts.append(round(rtt_c, 2))
        twopl_rtts.append(round(rtt_2pl, 2))
        bench[f"skew={int(skew * 100)}%"] = {
            "calvin_abort_pct": c_ab_pct,
            "twopl_2pc_abort_pct": t_ab_pct,
            "calvin_rtts_per_commit": round(rtt_c, 2),
            "twopl_2pc_rtts_per_commit": round(rtt_2pl, 2),
        }

    line_chart(
        title="Contention Abort Rate: Calvin Deterministic Log vs. 2PL + 2PC",
        subtitle="400 transfers (4 shards, 64 keys), share of attempts aborted: Calvin has no lock-conflict aborts",
        x_labels=[f"{int(s * 100)}%" for s in skews],
        series=[("2PL + 2PC Abort Rate (%)", twopl_abort_rates), ("Calvin Abort Rate (%)", calvin_abort_rates)],
        y_label="Aborted Attempts (%)",
        out_path=out_dir / "calvin_vs_2pc_aborts.svg",
    )

    grouped_bar_chart(
        title="Cross-Shard Network RTTs per Committed Transaction",
        subtitle="Calvin removes the 2-phase commit protocol (Prepare + Commit RTTs) via deterministic ordering",
        categories=[f"{int(s * 100)}% skew" for s in skews],
        series=[("2PL + 2PC RTTs/Commit", twopl_rtts), ("Calvin RTTs/Commit", calvin_rtts)],
        y_label="Average Cross-Shard RTTs",
        out_path=out_dir / "calvin_vs_2pc_rtts.svg",
    )

    return {"benchmarks": bench, "replica_determinism_verified": True}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
