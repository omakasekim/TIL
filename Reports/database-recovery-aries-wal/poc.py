#!/usr/bin/env python3
"""Year 4 Module 05: Database Recovery — ARIES Write-Ahead Logging (WAL).

Implements:
1. Buffer Pool + Disk storage with STEAL / NO-FORCE semantics and per-page `page_lsn`.
2. Write-Ahead Log (WAL) with LSNs, prev_lsn chaining, UPDATE, COMMIT, END,
   CHECKPOINT, and Compensation Log Records (CLR) with `undo_next_lsn`.
3. Full 3-phase ARIES crash recovery:
   - Phase 1 (Analysis): Rebuild Active Transaction Table (ATT) and Dirty Page Table (DPT)
     from the last fuzzy checkpoint.
   - Phase 2 (Redo): Repeat history forward from min(rec_lsn in DPT), skipping pages
     whose `page_lsn >= log.lsn`.
   - Phase 3 (Undo): Roll back loser transactions in reverse LSN order, writing CLRs
     so repeated crashes during recovery remain idempotent.
4. Benchmark measuring Redo/Undo log scans and recovery latency vs. checkpoint interval.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass
class LogRecord:
    lsn: int
    txn_id: int
    kind: str  # UPDATE, COMMIT, END, CLR, CHECKPOINT
    prev_lsn: int | None = None
    page_id: str | None = None
    before_val: int | None = None
    after_val: int | None = None
    undo_next_lsn: int | None = None
    att_snapshot: Dict[int, int] | None = None
    dpt_snapshot: Dict[str, int] | None = None


@dataclass
class Page:
    page_id: str
    value: int = 0
    page_lsn: int = 0


class AriesStorageEngine:
    """STEAL/NO-FORCE storage engine with ARIES WAL and 3-phase crash recovery."""

    def __init__(self) -> None:
        self.disk: Dict[str, Page] = {}
        self.buffer_pool: Dict[str, Page] = {}
        self.dirty_pages: Dict[str, int] = {}  # page_id -> rec_lsn
        self.active_txns: Dict[int, int] = {}  # txn_id -> last_lsn
        self.wal: List[LogRecord] = []
        self.last_checkpoint_lsn: int = 0
        self.next_lsn: int = 1

    def _append_log(self, rec: LogRecord) -> int:
        self.wal.append(rec)
        return rec.lsn

    def _get_page(self, page_id: str) -> Page:
        if page_id not in self.buffer_pool:
            if page_id in self.disk:
                p = self.disk[page_id]
                self.buffer_pool[page_id] = Page(p.page_id, p.value, p.page_lsn)
            else:
                self.buffer_pool[page_id] = Page(page_id, 0, 0)
        return self.buffer_pool[page_id]

    def update(self, txn_id: int, page_id: str, new_val: int) -> int:
        page = self._get_page(page_id)
        lsn = self.next_lsn
        self.next_lsn += 1
        prev = self.active_txns.get(txn_id)
        self._append_log(
            LogRecord(
                lsn=lsn,
                txn_id=txn_id,
                kind="UPDATE",
                prev_lsn=prev,
                page_id=page_id,
                before_val=page.value,
                after_val=new_val,
            )
        )
        page.value = new_val
        page.page_lsn = lsn
        self.active_txns[txn_id] = lsn
        if page_id not in self.dirty_pages:
            self.dirty_pages[page_id] = lsn
        return lsn

    def commit(self, txn_id: int) -> int:
        lsn = self.next_lsn
        self.next_lsn += 1
        prev = self.active_txns.get(txn_id)
        self._append_log(LogRecord(lsn=lsn, txn_id=txn_id, kind="COMMIT", prev_lsn=prev))
        end_lsn = self.next_lsn
        self.next_lsn += 1
        self._append_log(LogRecord(lsn=end_lsn, txn_id=txn_id, kind="END", prev_lsn=lsn))
        self.active_txns.pop(txn_id, None)
        return end_lsn

    def flush_page(self, page_id: str) -> None:
        """STEAL policy: dirty page may be flushed to disk even before commit."""
        if page_id in self.buffer_pool:
            p = self.buffer_pool[page_id]
            self.disk[page_id] = Page(p.page_id, p.value, p.page_lsn)
            self.dirty_pages.pop(page_id, None)

    def checkpoint(self) -> int:
        """Fuzzy checkpoint: log ATT & DPT snapshots without stalling active transactions."""
        lsn = self.next_lsn
        self.next_lsn += 1
        self._append_log(
            LogRecord(
                lsn=lsn,
                txn_id=0,
                kind="CHECKPOINT",
                att_snapshot=dict(self.active_txns),
                dpt_snapshot=dict(self.dirty_pages),
            )
        )
        self.last_checkpoint_lsn = lsn
        return lsn

    def crash(self) -> None:
        """Simulate power loss: wipe volatile buffer pool, ATT, and DPT; keep disk + WAL."""
        self.buffer_pool.clear()
        self.dirty_pages.clear()
        self.active_txns.clear()

    def recover(self) -> Dict[str, int]:
        """Run full 3-phase ARIES recovery: Analysis -> Redo -> Undo."""
        lsn_map = {rec.lsn: rec for rec in self.wal}
        att: Dict[int, int] = {}
        dpt: Dict[str, int] = {}

        # Phase 1: Analysis from last checkpoint
        start_idx = 0
        if self.last_checkpoint_lsn > 0:
            for idx, rec in enumerate(self.wal):
                if rec.lsn == self.last_checkpoint_lsn:
                    att = dict(rec.att_snapshot or {})
                    dpt = dict(rec.dpt_snapshot or {})
                    start_idx = idx + 1
                    break

        analysis_scanned = 0
        for rec in self.wal[start_idx:]:
            analysis_scanned += 1
            if rec.kind in ("COMMIT", "END"):
                # A logged COMMIT is final, even when the crash came before the END record
                att.pop(rec.txn_id, None)
            elif rec.txn_id != 0:
                att[rec.txn_id] = rec.lsn
            if rec.kind in ("UPDATE", "CLR") and rec.page_id is not None:
                if rec.page_id not in dpt:
                    dpt[rec.page_id] = rec.lsn

        # Phase 2: Redo (repeating history) from min rec_lsn in DPT
        redo_scanned = 0
        redo_applied = 0
        if dpt:
            min_rec_lsn = min(dpt.values())
            for rec in self.wal:
                if rec.lsn < min_rec_lsn:
                    continue
                redo_scanned += 1
                if rec.kind in ("UPDATE", "CLR") and rec.page_id is not None:
                    if rec.page_id not in dpt or rec.lsn < dpt[rec.page_id]:
                        continue
                    page = self._get_page(rec.page_id)
                    if page.page_lsn < rec.lsn:
                        assert rec.after_val is not None
                        page.value = rec.after_val
                        page.page_lsn = rec.lsn
                        redo_applied += 1

        # Phase 3: Undo loser transactions in reverse LSN order, writing CLRs
        undo_ops = 0
        to_undo: Set[int] = set(att.values())
        while to_undo:
            cur_lsn = max(to_undo)
            to_undo.remove(cur_lsn)
            rec = lsn_map[cur_lsn]
            if rec.kind == "CLR":
                if rec.undo_next_lsn is not None:
                    to_undo.add(rec.undo_next_lsn)
                else:
                    # Rollback was complete, only its END record was lost in the crash
                    end_lsn = self.next_lsn
                    self.next_lsn += 1
                    self._append_log(LogRecord(lsn=end_lsn, txn_id=rec.txn_id, kind="END", prev_lsn=cur_lsn))
                continue
            if rec.kind == "UPDATE" and rec.page_id is not None:
                assert rec.before_val is not None
                page = self._get_page(rec.page_id)
                clr_lsn = self.next_lsn
                self.next_lsn += 1
                self._append_log(
                    LogRecord(
                        lsn=clr_lsn,
                        txn_id=rec.txn_id,
                        kind="CLR",
                        prev_lsn=att.get(rec.txn_id),
                        page_id=rec.page_id,
                        after_val=rec.before_val,
                        undo_next_lsn=rec.prev_lsn,
                    )
                )
                page.value = rec.before_val
                page.page_lsn = clr_lsn
                att[rec.txn_id] = clr_lsn
                undo_ops += 1
                if rec.prev_lsn is not None:
                    to_undo.add(rec.prev_lsn)
                else:
                    end_lsn = self.next_lsn
                    self.next_lsn += 1
                    self._append_log(LogRecord(lsn=end_lsn, txn_id=rec.txn_id, kind="END", prev_lsn=clr_lsn))
            elif rec.prev_lsn is not None:
                to_undo.add(rec.prev_lsn)

        # Flush recovered state to disk
        for pid in list(self.buffer_pool.keys()):
            self.flush_page(pid)

        return {
            "analysis_scanned": analysis_scanned,
            "redo_scanned": redo_scanned,
            "redo_applied": redo_applied,
            "undo_ops": undo_ops,
            "losers_aborted": len(att),
        }


def simulate_checkpoint_interval(n_txns: int = 120, checkpoint_every: int = 30) -> Dict[str, int]:
    """Run committed + in-flight transactions with periodic checkpoints, then crash and recover."""
    eng = AriesStorageEngine()
    expected: Dict[str, int] = {}

    for t in range(1, n_txns + 1):
        pid = f"P{t % 20}"
        val = t * 10
        eng.update(txn_id=t, page_id=pid, new_val=val)
        # Last 5 transactions are uncommitted losers at crash time
        if t <= n_txns - 5:
            eng.commit(txn_id=t)
            expected[pid] = val
        else:
            # Force STEAL on one loser page to prove Undo restores disk state
            if t == n_txns - 2:
                eng.flush_page(pid)
        if checkpoint_every > 0 and t % checkpoint_every == 0:
            # Flush half the dirty pages before fuzzy checkpoint
            for k in list(eng.dirty_pages.keys())[:10]:
                eng.flush_page(k)
            eng.checkpoint()

    eng.crash()
    stats = eng.recover()
    for pid, val in expected.items():
        assert eng.disk[pid].value == val, f"Mismatch on {pid}: {eng.disk[pid].value} != {val}"
    stats["wal_records"] = len(eng.wal)
    stats["checkpoint_interval"] = checkpoint_every
    return stats


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    intervals = [0, 60, 30, 15]
    labels = ["No Checkpoint", "Every 60 Txns", "Every 30 Txns", "Every 15 Txns"]
    # 120 is a multiple of every interval, so the crash comes right after a checkpoint (best case);
    # with 119 transactions it comes just before the next one (worst case)
    results = [simulate_checkpoint_interval(n_txns=120, checkpoint_every=iv) for iv in intervals]
    worst_case = [simulate_checkpoint_interval(n_txns=119, checkpoint_every=iv) for iv in intervals]

    grouped_bar_chart(
        title="ARIES Recovery Log Scan Cost vs. Checkpoint Frequency",
        subtitle="120 transactions (5 in-flight losers at crash); frequent checkpoints bound Analysis & Redo",
        categories=labels,
        series=[
            ("Analysis Records Scanned", [float(r["analysis_scanned"]) for r in results]),
            ("Redo Records Scanned", [float(r["redo_scanned"]) for r in results]),
            ("Redo Pages Applied", [float(r["redo_applied"]) for r in results]),
        ],
        y_label="Log Records / Operations (lower is better)",
        out_path=out_dir / "aries_checkpoint_recovery.svg",
    )

    bar_chart(
        title="Total Recovery Operations (Analysis + Redo + Undo) by Checkpoint Policy",
        subtitle="Best case: 120 transactions, the crash comes right after the last checkpoint",
        labels=labels,
        values=[float(r["analysis_scanned"] + r["redo_scanned"] + r["undo_ops"]) for r in results],
        y_label="Total Recovery Steps",
        out_path=out_dir / "aries_total_recovery_work.svg",
        colors=["#f43f5e", "#f59e0b", "#38bdf8", "#34d399"],
    )

    return {"runs": results, "worst_case_runs": worst_case}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
