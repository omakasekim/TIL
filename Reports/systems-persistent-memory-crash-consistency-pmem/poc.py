#!/usr/bin/env python3
"""Persistent Memory (PMEM) Crash Consistency: CLWB/SFENCE & Undo Logging Simulator.

Implements:
1. Non-Volatile Memory (NVM / PMEM) hierarchy simulator:
   - Volatile CPU Write-Back Cache holding dirty cache lines that the hardware
     may evict to NVM in ARBITRARY order (out-of-order cache line writeback).
   - Explicit persistence primitives: `clwb(addr)` (queues dirty line to ADR
     persistence domain) and `sfence()` (drains all queued CLWBs to durable NVM).
2. Exhaustive Crash-Injection Verifier:
   - Records every store/clwb/sfence instruction in a transaction (atomic bank
     transfer of $100 from Account A to Account B, invariant A + B == 2000).
   - Simulates a power failure at every instruction boundary and enumerates every NVM
     image the hardware could leave: each line holds any value stored to it since its
     last completed CLWB + SFENCE.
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

import itertools
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Sequence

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
    pending_clwb: Dict[str, int] = field(default_factory=dict)  # addr -> value written back
    ops: List[PMEMTraceOp] = field(default_factory=list)

    def store(self, addr: str, val: int) -> None:
        self.cache[addr] = val
        self.ops.append(PMEMTraceOp("STORE", addr, val))

    def clwb(self, addr: str) -> None:
        if addr in self.cache:
            self.pending_clwb[addr] = self.cache[addr]
        self.ops.append(PMEMTraceOp("CLWB", addr, 0))

    def sfence(self) -> None:
        # Only what CLWB wrote back is durable: a store issued after the CLWB is not
        self.nvm.update(self.pending_clwb)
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


def crash_images(trace: Sequence[PMEMTraceOp], init_nvm: Dict[str, int]) -> Iterator[Dict[str, int]]:
    """Yield every possible NVM image after a power failure at each instruction boundary.

    values[addr] lists what the line may hold in NVM, oldest first: the last value known to be
    durable, then each later store, since the cache may evict the line after any of them.
    """
    values = {addr: [val] for addr, val in init_nvm.items()}
    written_back: Dict[str, int] = {}  # addr -> index in values[addr] covered by a pending CLWB
    for op in trace:
        if op.kind == "STORE":
            values[op.addr].append(op.val)
        elif op.kind == "CLWB":
            written_back[op.addr] = len(values[op.addr]) - 1
        elif op.kind == "SFENCE":
            for addr, idx in written_back.items():
                values[addr] = values[addr][idx:]
            written_back.clear()
        # A value stored twice is one possible content, so each image is listed once per crash point
        for combo in itertools.product(*(dict.fromkeys(vals) for vals in values.values())):
            yield dict(zip(values, combo))


def check_crash_consistency(mode: str) -> Dict[str, object]:
    """Recover from every reachable crash image of the transfer and count the torn results."""
    dev = execute_transfer(mode)
    init_nvm = {"acct_a": 1000, "acct_b": 1000, "undo_valid": 0, "undo_a": 0, "undo_b": 0}
    total_crashes = 0
    corrupted = 0
    for image in crash_images(dev.ops, init_nvm):
        total_crashes += 1
        recovered = recover_nvm(image)
        # Consistency invariant: either pre-tx (1000, 1000) or post-tx (900, 1100), NEVER torn!
        if (recovered["acct_a"], recovered["acct_b"]) not in ((1000, 1000), (900, 1100)):
            corrupted += 1
    clwb_count = sum(o.kind == "CLWB" for o in dev.ops)
    sfence_count = sum(o.kind == "SFENCE" for o in dev.ops)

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
    rows = [check_crash_consistency(m) for m in modes]
    return {"protocol_rows": rows}


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    bar_chart(
        title="PMEM Crash Corruption Rate Under Out-of-Order Cache Eviction",
        subtitle="Percentage of all reachable power-fail states violating atomicity (A+B == 2000)",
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
