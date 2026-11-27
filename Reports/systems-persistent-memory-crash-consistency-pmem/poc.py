#!/usr/bin/env python3
"""Persistent Memory (PMEM) Crash Consistency: CLWB/SFENCE & Undo Logging Simulator.

Implements:
1. Non-Volatile Memory (NVM / PMEM) hierarchy simulator:
   - Volatile CPU Write-Back Cache holding dirty cache lines that the hardware
     may evict to NVM in ARBITRARY order (out-of-order cache line writeback).
   - Explicit persistence primitives: `clwb(addr)` (queues dirty line to ADR
     persistence domain) and `sfence()` (drains all queued CLWBs to durable NVM).
2. Crash-Injection Exhaustive Verifier:
   - Records every store/clwb/sfence instruction in a transaction (atomic bank
     transfer of $100 from Account A to Account B, invariant A + B == 2000).
   - Simulates power-failure crashes at every instruction boundary AND across
     random subsets of dirty cache-line evictions to detect torn/corrupted states.
3. Protocol Comparison:
   - `naive_inplace`: Direct updates to A and B without logging or fences.
   - `clwb_no_sfence`: Issues CLWB after each write but omits SFENCE (reordering
     between log and data still corrupts NVM!).
   - `undo_log_clwb_sfence`: Strict Undo-Log WAL (write undo records -> CLWB ->
     SFENCE -> set log_valid=1 -> CLWB -> SFENCE -> update A, B -> CLWB -> SFENCE
     -> clear log_valid=0 -> CLWB -> SFENCE), achieving 0% corruption across all
     crash states with deterministic recovery.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass
class PMEMTraceOp:
    kind: str  # "STORE", "CLWB", "SFENCE"
    addr: str = ""
    val: int = 0


@dataclass
class PMEMDevice:
    """Simulated byte-addressable PMEM with volatile CPU cache + durable NVM."""

    nvm: Dict[str, int]
    cache: Dict[str, int] = field(default_factory=dict)
    pending_clwb: List[str] = field(default_factory=list)
    ops: List[PMEMTraceOp] = field(default_factory=list)

    def store(self, addr: str, val: int) -> None:
        self.cache[addr] = val
        self.ops.append(PMEMTraceOp("STORE", addr, val))

    def clwb(self, addr: str) -> None:
        if addr in self.cache and addr not in self.pending_clwb:
            self.pending_clwb.append(addr)
        self.ops.append(PMEMTraceOp("CLWB", addr, 0))

    def sfence(self) -> None:
        for addr in self.pending_clwb:
            if addr in self.cache:
                self.nvm[addr] = self.cache[addr]
        self.pending_clwb.clear()
        self.ops.append(PMEMTraceOp("SFENCE", "", 0))

    def read(self, addr: str) -> int:
        return self.cache.get(addr, self.nvm[addr])


def execute_transfer(mode: str, amount: int = 100) -> PMEMDevice:
    """Run one atomic transfer A -= amount; B += amount under the selected persistence protocol."""
    init_nvm = {
        "acct_a": 1000,
        "acct_b": 1000,
        "undo_valid": 0,
        "undo_a": 0,
        "undo_b": 0,
    }
    dev = PMEMDevice(nvm=dict(init_nvm))
    old_a = dev.read("acct_a")
    old_b = dev.read("acct_b")

    if mode == "naive_inplace":
        dev.store("acct_a", old_a - amount)
        dev.store("acct_b", old_b + amount)
    elif mode == "clwb_no_sfence":
        # Writes undo log + data with CLWB but omits SFENCE barriers -> lines persist in arbitrary order!
        dev.store("undo_a", old_a)
        dev.store("undo_b", old_b)
        dev.clwb("undo_a")
        dev.clwb("undo_b")
        dev.store("undo_valid", 1)
        dev.clwb("undo_valid")
        dev.store("acct_a", old_a - amount)
        dev.store("acct_b", old_b + amount)
        dev.clwb("acct_a")
        dev.clwb("acct_b")
        dev.store("undo_valid", 0)
        dev.clwb("undo_valid")
    elif mode == "undo_log_clwb_sfence":
        # Strict PMEM Undo-Log protocol with CLWB + SFENCE ordering barriers:
        # Step 1: Persist undo records before marking log valid
        dev.store("undo_a", old_a)
        dev.store("undo_b", old_b)
        dev.clwb("undo_a")
        dev.clwb("undo_b")
        dev.sfence()
        # Step 2: Persist valid bit before mutating live data
        dev.store("undo_valid", 1)
        dev.clwb("undo_valid")
        dev.sfence()
        # Step 3: Mutate live data and persist both accounts
        dev.store("acct_a", old_a - amount)
        dev.store("acct_b", old_b + amount)
        dev.clwb("acct_a")
        dev.clwb("acct_b")
        dev.sfence()
        # Step 4: Commit by clearing undo_valid and persisting
        dev.store("undo_valid", 0)
        dev.clwb("undo_valid")
        dev.sfence()
    else:
        raise ValueError(f"Unknown mode: {mode}")
    return dev


def recover_nvm(nvm_image: Dict[str, int]) -> Dict[str, int]:
    """Post-crash recovery routine: if undo_valid == 1, roll back A and B from undo log."""
    img = dict(nvm_image)
    if img["undo_valid"] == 1:
        img["acct_a"] = img["undo_a"]
        img["acct_b"] = img["undo_b"]
        img["undo_valid"] = 0
    return img


def check_crash_consistency(mode: str, samples_per_point: int = 25, seed: int = 42) -> Dict[str, object]:
    """Replay trace step-by-step and inject power failures with arbitrary cache-line subset evictions."""
    dev = execute_transfer(mode)
    rng = random.Random(seed)
    init_nvm = {"acct_a": 1000, "acct_b": 1000, "undo_valid": 0, "undo_a": 0, "undo_b": 0}

    nvm = dict(init_nvm)
    dirty_cache: Dict[str, int] = {}
    pending_clwb: Set[str] = set()

    total_crashes = 0
    corrupted = 0
    clwb_count = 0
    sfence_count = 0

    for op in dev.ops:
        if op.kind == "STORE":
            dirty_cache[op.addr] = op.val
        elif op.kind == "CLWB":
            clwb_count += 1
            if op.addr in dirty_cache:
                pending_clwb.add(op.addr)
        elif op.kind == "SFENCE":
            sfence_count += 1
            for addr in pending_clwb:
                if addr in dirty_cache:
                    nvm[addr] = dirty_cache.pop(addr)
            pending_clwb.clear()

        # At this crash point, any subset of currently dirty cache lines could have been evicted to NVM!
        dirty_keys = list(dirty_cache.keys())
        for _ in range(samples_per_point):
            total_crashes += 1
            crashed_nvm = dict(nvm)
            for k in dirty_keys:
                if rng.random() < 0.5:
                    crashed_nvm[k] = dirty_cache[k]
            recovered = recover_nvm(crashed_nvm)
            # Consistency invariant: either pre-tx (1000, 1000) or post-tx (900, 1100), NEVER torn!
            pair = (recovered["acct_a"], recovered["acct_b"])
            if pair not in ((1000, 1000), (900, 1100)):
                corrupted += 1

    # Modeled latency: store=4ns, clwb=40ns, sfence=120ns
    est_latency_ns = sum(4 if o.kind == "STORE" else (40 if o.kind == "CLWB" else 120) for o in dev.ops)
    return {
        "mode": mode,
        "total_ops": len(dev.ops),
        "clwb_count": clwb_count,
        "sfence_count": sfence_count,
        "crashes_tested": total_crashes,
        "corrupted_states": corrupted,
        "corruption_rate_pct": round(100.0 * corrupted / max(total_crashes, 1), 2),
        "est_latency_ns": est_latency_ns,
    }


def run_benchmarks() -> Dict[str, object]:
    modes = ["naive_inplace", "clwb_no_sfence", "undo_log_clwb_sfence"]
    rows = [check_crash_consistency(m, samples_per_point=30, seed=42) for m in modes]
    return {"protocol_rows": rows}


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    bar_chart(
        title="PMEM Crash Corruption Rate Under Out-of-Order Cache Eviction",
        subtitle="Percentage of injected power-fail states violating atomicity (A+B == 2000)",
        labels=["Naive In-Place", "CLWB (No SFENCE)", "Undo Log + CLWB/SFENCE"],
        values=[r["corruption_rate_pct"] for r in res["protocol_rows"]],
        y_label="Corrupted Crash States (%)",
        out_path=out_dir / "pmem_corruption_rate.svg",
    )

    bar_chart(
        title="PMEM Transaction Persistence Latency (ns)",
        subtitle="Cost of CLWB (40 ns) + SFENCE (120 ns) ordering barriers for 0% corruption",
        labels=["Naive In-Place", "CLWB (No SFENCE)", "Undo Log + CLWB/SFENCE"],
        values=[r["est_latency_ns"] for r in res["protocol_rows"]],
        y_label="Transaction Latency (ns)",
        out_path=out_dir / "pmem_latency_overhead.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
