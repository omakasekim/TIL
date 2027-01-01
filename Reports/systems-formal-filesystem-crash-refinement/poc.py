#!/usr/bin/env python3
"""Formal Filesystem Crash Refinement: Crash-Hoare Verification & WAL Recovery.

Implements:
1. Abstract Filesystem Specification (`SpecState`): atomic multi-block transaction
   mapping keys to committed values.
2. Concrete Disk Model (`DiskModel`) with an unordered volatile write-back buffer
   cache: on power loss, any arbitrary subset of unflushed pending writes may
   persist to disk while others are lost.
3. Two concrete filesystem implementations:
   - `NaiveInPlaceFS`: writes data and metadata blocks directly without barriers.
   - `WALRefinedFS`: Write-Ahead Logging with checksummed commit record, barrier
     (`fsync`) before checkpoint, and idempotent crash recovery (`recover()`).
4. Exhaustive Crash-State Model Checker (`verify_crash_refinement`): enumerates
   all 2^k possible post-crash disk images across unflushed write subsets, runs
   `recover()`, and checks Crash Refinement:
     abstract(recover(d_crash)) in {S_old, S_new}
   plus Double-Crash Idempotence (crashing mid-recovery still refines {S_old, S_new}).
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


def block_checksum(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class DiskWrite:
    addr: str
    value: str


class DiskModel:
    """Block device with durable state and unordered volatile write-back cache."""

    def __init__(self, durable: Dict[str, str] | None = None) -> None:
        self.durable: Dict[str, str] = dict(durable or {})
        self.pending: List[DiskWrite] = []
        self.barrier_count: int = 0

    def write(self, addr: str, value: str) -> None:
        self.pending.append(DiskWrite(addr, value))

    def flush_barrier(self) -> List[Dict[str, str]]:
        """Enumerate all 2^k crash subsets of pending writes before barrier commits."""
        k = len(self.pending)
        crash_images: List[Dict[str, str]] = []
        for mask in range(1 << k):
            img = dict(self.durable)
            for idx in range(k):
                if (mask >> idx) & 1:
                    w = self.pending[idx]
                    img[w.addr] = w.value
            crash_images.append(img)
        # Apply full flush to durable state
        for w in self.pending:
            self.durable[w.addr] = w.value
        self.pending.clear()
        self.barrier_count += 1
        return crash_images


def abstract_naive(disk: Dict[str, str], keys: List[str]) -> Tuple[Tuple[str, str], ...]:
    """Abstraction function for NaiveInPlaceFS: directly reads data blocks."""
    return tuple((k, disk.get(f"data:{k}", "v0")) for k in keys)


def recover_wal(disk: Dict[str, str], keys: List[str]) -> Dict[str, str]:
    """Idempotent WAL recovery: replay log iff commit record checksum matches all log entries."""
    recovered = dict(disk)
    commit_rec = recovered.get("wal:commit")
    if commit_rec:
        parts = commit_rec.split("|")
        if len(parts) == 2:
            tx_id, expected_sig = parts
            entries: List[Tuple[str, str]] = []
            valid = True
            for k in keys:
                raw = recovered.get(f"wal:{tx_id}:{k}")
                if raw is None:
                    valid = False
                    break
                entries.append((k, raw))
            if valid:
                digest_input = ";".join(f"{k}={v}" for k, v in entries)
                if block_checksum(digest_input) == expected_sig:
                    for k, v in entries:
                        recovered[f"data:{k}"] = v
    return recovered


def recovery_crash_images(disk: Dict[str, str], recovered: Dict[str, str]) -> List[Dict[str, str]]:
    """Every disk image a second crash can leave while the recovery writes are still unflushed."""
    writes = [(addr, value) for addr, value in recovered.items() if disk.get(addr) != value]
    images: List[Dict[str, str]] = []
    for mask in range(1 << len(writes)):
        img = dict(disk)
        img.update(w for idx, w in enumerate(writes) if (mask >> idx) & 1)
        images.append(img)
    return images


def abstract_wal(disk: Dict[str, str], keys: List[str]) -> Tuple[Tuple[str, str], ...]:
    """Abstraction function for WALRefinedFS: recover(disk) then read data blocks."""
    rec = recover_wal(disk, keys)
    return tuple((k, rec.get(f"data:{k}", "v0")) for k in keys)


def verify_naive_fs(num_blocks: int) -> Dict[str, object]:
    """Run exhaustive crash-state check on NaiveInPlaceFS for a multi-block update."""
    keys = [f"b{i}" for i in range(num_blocks)]
    disk = DiskModel({f"data:{k}": "v0" for k in keys})
    s_old = tuple((k, "v0") for k in keys)
    s_new = tuple((k, "v1") for k in keys)

    # Naive FS writes all blocks without WAL or commit atomicity
    for k in keys:
        disk.write(f"data:{k}", "v1")
    crash_images = disk.flush_barrier()

    violations = 0
    for img in crash_images:
        abs_state = abstract_naive(img, keys)
        if abs_state not in (s_old, s_new):
            violations += 1

    return {
        "blocks": num_blocks,
        "crash_states": len(crash_images),
        "violations": violations,
        "barriers": disk.barrier_count,
    }


def verify_wal_refined_fs(num_blocks: int) -> Dict[str, object]:
    """Run exhaustive crash-state + double-crash refinement check on WALRefinedFS."""
    keys = [f"b{i}" for i in range(num_blocks)]
    disk = DiskModel({f"data:{k}": "v0" for k in keys})
    s_old = tuple((k, "v0") for k in keys)
    s_new = tuple((k, "v1") for k in keys)
    tx_id = "tx1"

    all_crash_images: List[Dict[str, str]] = []

    # Phase 1: Write log entries + barrier
    for k in keys:
        disk.write(f"wal:{tx_id}:{k}", "v1")
    all_crash_images.extend(disk.flush_barrier())

    # Phase 2: Write checksummed commit record + barrier
    digest_input = ";".join(f"{k}=v1" for k in keys)
    sig = block_checksum(digest_input)
    disk.write("wal:commit", f"{tx_id}|{sig}")
    all_crash_images.extend(disk.flush_barrier())

    # Phase 3: Checkpoint log to home data blocks + barrier
    for k in keys:
        disk.write(f"data:{k}", "v1")
    all_crash_images.extend(disk.flush_barrier())

    # Phase 4: Truncate/clear commit record + barrier
    disk.write("wal:commit", "")
    all_crash_images.extend(disk.flush_barrier())

    violations = 0
    double_crash_states = 0
    double_crash_violations = 0
    for img in all_crash_images:
        abs_state = abstract_wal(img, keys)
        if abs_state not in (s_old, s_new):
            violations += 1
        # Double-crash idempotence: crash again at any point of the recovery, then recover.
        # The image with every recovery write applied covers a second run after a full one.
        for img2 in recovery_crash_images(img, recover_wal(img, keys)):
            double_crash_states += 1
            abs_rec2 = abstract_wal(img2, keys)
            if abs_rec2 != abs_state or abs_rec2 not in (s_old, s_new):
                double_crash_violations += 1

    return {
        "blocks": num_blocks,
        "crash_states": len(all_crash_images),
        "violations": violations,
        "double_crash_states": double_crash_states,
        "double_crash_violations": double_crash_violations,
        "barriers": disk.barrier_count,
    }


def run_benchmark() -> Dict[str, object]:
    t0 = time.perf_counter()
    block_sizes = [2, 4, 6, 8]
    rows: List[Dict[str, object]] = []
    for b in block_sizes:
        t_s = time.perf_counter()
        naive = verify_naive_fs(b)
        wal = verify_wal_refined_fs(b)
        ms = round((time.perf_counter() - t_s) * 1000.0, 2)
        rows.append(
            {
                "blocks": b,
                "naive_states": naive["crash_states"],
                "naive_violations": naive["violations"],
                "wal_states": wal["crash_states"],
                "wal_violations": wal["violations"],
                "wal_double_crash_states": wal["double_crash_states"],
                "wal_double_crash_violations": wal["double_crash_violations"],
                "wal_barriers": wal["barriers"],
                "verify_ms": ms,
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Crash-Refinement Violations: Naive In-Place vs. WAL-Refined FS",
        subtitle="Exhaustive power-loss subset enumeration across transaction block sizes",
        categories=[f"{r['blocks']} blks" for r in rows],
        series=[
            ("Naive In-Place Violations", [float(r["naive_violations"]) for r in rows]),
            ("WAL-Refined Violations", [float(r["wal_violations"]) for r in rows]),
        ],
        y_label="Violating Crash States",
        out_path=charts_dir / "crash_refinement_violations.svg",
    )

    line_chart(
        title="Exhaustive Crash-State Space Verified per Transaction Size",
        subtitle="Total power-loss disk images checked under unordered write-back cache",
        x_labels=[f"{r['blocks']} blks" for r in rows],
        series=[
            ("WAL Crash States Checked", [float(r["wal_states"]) for r in rows]),
            ("Naive Crash States Checked", [float(r["naive_states"]) for r in rows]),
        ],
        y_label="Crash Disk Images",
        out_path=charts_dir / "crash_state_exploration.svg",
    )

    return {
        "rows": rows,
        "total_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
