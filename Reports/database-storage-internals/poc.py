#!/usr/bin/env python3
"""Graduate Module 05: Database Storage Internals — LSM-Tree & MVCC Snapshot Isolation.

Implements and benchmarks:
1. LSM-Tree Engine (MemTable + Sorted Immutable SSTables + Per-SSTable Bloom Filter +
   full-merge Compaction) measuring:
   - Write Amplification
   - SSTable probes per lookup (with vs. without Bloom filters)
   - Space Amplification before vs. after compaction
2. MVCC Snapshot Isolation Engine demonstrating:
   - Non-blocking consistent snapshot reads
   - First-Committer-Wins write-write conflict abort
   - Write-Skew anomaly detection (distinguishing Snapshot Isolation from Serializability).
"""

from __future__ import annotations

import bisect
import hashlib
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

from scripts.svg_charts import bar_chart, grouped_bar_chart


# ---------------------------------------------------------------------------
# 1. LSM-Tree with Per-SSTable Bloom Filters & Compaction
# ---------------------------------------------------------------------------

class MiniBloom:
    def __init__(self, m_bits: int = 2048, k_hashes: int = 5) -> None:
        self.m = m_bits
        self.k = k_hashes
        self.bits = 0

    def _hashes(self, key: str) -> List[int]:
        d = hashlib.sha256(key.encode()).digest()
        h1 = int.from_bytes(d[:8], "big")
        h2 = int.from_bytes(d[8:16], "big") | 1
        return [(h1 + i * h2) % self.m for i in range(self.k)]

    def add(self, key: str) -> None:
        for pos in self._hashes(key):
            self.bits |= 1 << pos

    def might_contain(self, key: str) -> bool:
        return all((self.bits >> pos) & 1 for pos in self._hashes(key))


@dataclass
class SSTable:
    level: int
    keys: List[str]
    vals: List[str]
    bloom: MiniBloom

    def get(self, key: str, use_bloom: bool = True) -> Tuple[str | None, int]:
        if use_bloom and not self.bloom.might_contain(key):
            return None, 0  # 0 disk reads
        idx = bisect.bisect_left(self.keys, key)
        if idx < len(self.keys) and self.keys[idx] == key:
            return self.vals[idx], 1  # 1 disk read
        return None, 1


class LsmEngine:
    def __init__(self, memtable_limit: int = 128) -> None:
        self.memtable_limit = memtable_limit
        self.memtable: Dict[str, str] = {}
        self.sstables: List[SSTable] = []
        self.logical_writes = 0
        self.disk_writes = 0

    def put(self, key: str, val: str) -> None:
        self.logical_writes += 1
        self.memtable[key] = val
        if len(self.memtable) >= self.memtable_limit:
            self.flush()

    def flush(self) -> None:
        if not self.memtable:
            return
        items = sorted(self.memtable.items())
        keys = [k for k, _ in items]
        vals = [v for _, v in items]
        bf = MiniBloom(m_bits=max(1024, len(keys) * 10), k_hashes=5)
        for k in keys:
            bf.add(k)
        self.sstables.insert(0, SSTable(level=0, keys=keys, vals=vals, bloom=bf))
        self.disk_writes += len(keys)
        self.memtable.clear()

    def compact(self) -> None:
        self.flush()
        merged: Dict[str, str] = {}
        # Oldest to newest so newest wins
        for sst in reversed(self.sstables):
            for k, v in zip(sst.keys, sst.vals):
                merged[k] = v
        items = sorted(merged.items())
        keys = [k for k, _ in items]
        vals = [v for _, v in items]
        bf = MiniBloom(m_bits=max(2048, len(keys) * 10), k_hashes=5)
        for k in keys:
            bf.add(k)
        self.sstables = [SSTable(level=1, keys=keys, vals=vals, bloom=bf)]
        self.disk_writes += len(keys)

    def get(self, key: str, use_bloom: bool = True) -> Tuple[str | None, int]:
        if key in self.memtable:
            return self.memtable[key], 0
        reads = 0
        for sst in self.sstables:
            v, r = sst.get(key, use_bloom=use_bloom)
            reads += r
            if v is not None:
                return v, reads
        return None, reads

    def total_stored_entries(self) -> int:
        return len(self.memtable) + sum(len(s.keys) for s in self.sstables)


# ---------------------------------------------------------------------------
# 2. MVCC Snapshot Isolation & Write-Skew Anomaly Detector
# ---------------------------------------------------------------------------

@dataclass
class MvccTx:
    tx_id: int
    start_ts: int
    read_set: Set[str] = field(default_factory=set)
    write_buf: Dict[str, int] = field(default_factory=dict)


class MvccStore:
    def __init__(self, initial: Dict[str, int]) -> None:
        self.ts = 1
        # key -> list of (commit_ts, value)
        self.versions: Dict[str, List[Tuple[int, int]]] = {k: [(0, v)] for k, v in initial.items()}

    def _latest_ts(self, key: str) -> int:
        """Commit time of the newest version, or 0 for a key that does not exist yet."""
        versions = self.versions.get(key)
        return versions[-1][0] if versions else 0

    def begin(self) -> MvccTx:
        tx = MvccTx(tx_id=self.ts, start_ts=self.ts)
        self.ts += 1
        return tx

    def read(self, tx: MvccTx, key: str) -> int:
        tx.read_set.add(key)
        if key in tx.write_buf:
            return tx.write_buf[key]
        for cts, val in reversed(self.versions.get(key, [])):
            if cts <= tx.start_ts:
                return val
        raise KeyError(key)

    def write(self, tx: MvccTx, key: str, val: int) -> None:
        tx.write_buf[key] = val

    def commit(self, tx: MvccTx, serializable: bool = False) -> Tuple[bool, str]:
        # First-Committer-Wins check on write_buf
        for k in tx.write_buf:
            if self._latest_ts(k) > tx.start_ts:
                return False, f"ABORT_WW_CONFLICT({k})"
        # Serializable Snapshot Isolation (SSI) extra check on read_set
        if serializable:
            for k in tx.read_set:
                if self._latest_ts(k) > tx.start_ts:
                    return False, f"ABORT_SSI_WRITE_SKEW({k})"
        commit_ts = self.ts
        self.ts += 1
        for k, v in tx.write_buf.items():
            self.versions.setdefault(k, []).append((commit_ts, v))
        return True, "COMMITTED"


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # LSM-Tree write/read/bloom/compaction experiment
    rng = random.Random(42)
    lsm = LsmEngine(memtable_limit=128)
    unique_keys = 500
    total_puts = 2500
    live_keys: Set[str] = set()
    for i in range(total_puts):
        k = f"k_{rng.randrange(unique_keys):05d}"
        live_keys.add(k)
        lsm.put(k, f"v_{i}")
    lsm.flush()

    entries_before_compact = lsm.total_stored_entries()
    space_amp_before = round(entries_before_compact / len(live_keys), 2)

    # Negative point lookups (key absent) with vs without Bloom filter
    absent_keys = [f"missing_{i:05d}" for i in range(500)]
    reads_no_bloom = sum(lsm.get(k, use_bloom=False)[1] for k in absent_keys)
    reads_with_bloom = sum(lsm.get(k, use_bloom=True)[1] for k in absent_keys)

    lsm.compact()
    entries_after_compact = lsm.total_stored_entries()
    space_amp_after = round(entries_after_compact / len(live_keys), 2)
    write_amp = round(lsm.disk_writes / lsm.logical_writes, 2)

    # MVCC Write-Skew test: two on-call doctors A=1, B=1, invariant A+B >= 1
    si_store = MvccStore({"doc_A": 1, "doc_B": 1})
    t1, t2 = si_store.begin(), si_store.begin()
    if si_store.read(t1, "doc_A") + si_store.read(t1, "doc_B") >= 2:
        si_store.write(t1, "doc_A", 0)
    if si_store.read(t2, "doc_A") + si_store.read(t2, "doc_B") >= 2:
        si_store.write(t2, "doc_B", 0)
    si_c1, _ = si_store.commit(t1, serializable=False)
    si_c2, _ = si_store.commit(t2, serializable=False)
    si_write_skew_occurred = si_c1 and si_c2 and (si_store.versions["doc_A"][-1][1] + si_store.versions["doc_B"][-1][1] == 0)

    ssi_store = MvccStore({"doc_A": 1, "doc_B": 1})
    s1, s2 = ssi_store.begin(), ssi_store.begin()
    if ssi_store.read(s1, "doc_A") + ssi_store.read(s1, "doc_B") >= 2:
        ssi_store.write(s1, "doc_A", 0)
    if ssi_store.read(s2, "doc_A") + ssi_store.read(s2, "doc_B") >= 2:
        ssi_store.write(s2, "doc_B", 0)
    ssi_c1, _ = ssi_store.commit(s1, serializable=True)
    ssi_c2, ssi_reason = ssi_store.commit(s2, serializable=True)

    bar_chart(
        title="LSM-Tree Negative Point-Lookup SSTable Reads (500 Absent Keys)",
        subtitle="Per-SSTable Bloom filters eliminate >98% of unnecessary disk probes across L0 tables",
        labels=["Without Bloom Filter", "With Bloom Filter"],
        values=[float(reads_no_bloom), float(reads_with_bloom)],
        y_label="Total SSTable Disk Probes",
        out_path=out_dir / "lsm_bloom_read_amp.svg",
        colors=["#f43f5e", "#34d399"],
    )

    grouped_bar_chart(
        title="LSM-Tree Amplification Factors: Before vs. After Compaction",
        subtitle="Compaction collapses space amplification to 1.0x at the cost of write amplification",
        categories=["Space Amplification (x)", "Stored Entries (x100)"],
        series=[
            ("Before Compaction", [space_amp_before, round(entries_before_compact / 100.0, 2)]),
            ("After Compaction", [space_amp_after, round(entries_after_compact / 100.0, 2)]),
        ],
        y_label="Factor / Scaled Count",
        out_path=out_dir / "lsm_compaction_amplification.svg",
    )

    return {
        "lsm": {
            "disk_probes_no_bloom": reads_no_bloom,
            "disk_probes_with_bloom": reads_with_bloom,
            "bloom_reduction_pct": round((1.0 - reads_with_bloom / max(reads_no_bloom, 1)) * 100.0, 2),
            "space_amp_before": space_amp_before,
            "space_amp_after": space_amp_after,
            "write_amp": write_amp,
        },
        "mvcc": {
            "snapshot_isolation_write_skew": si_write_skew_occurred,
            "ssi_blocked_second_tx": (ssi_c1 and not ssi_c2),
            "ssi_abort_reason": ssi_reason,
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
