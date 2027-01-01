#!/usr/bin/env python3
"""Year 4 Module 02: Garbage Collection — Mark-and-Sweep vs. Generational GC.

Implements:
1. Managed object heap with reference graphs, root sets, and explicit object ages.
2. Stop-the-World Mark-and-Sweep collector traversing the entire live graph on every
   collection cycle.
3. Generational Collector (Nursery + Old Generation) with a write barrier that
   maintains a remembered set of old->young cross-generational pointers, enabling
   fast Minor GCs and infrequent Major GCs.
4. Simulation under the Weak Generational Hypothesis (88% short-lived allocations)
   counting pause work (avg/p95/max), objects scanned, and reclaimed memory. Both
   collectors get the same heap size.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class HeapObject:
    obj_id: int
    size: int
    gen: int = 0  # 0 = nursery, 1 = old
    age: int = 0
    refs: Set[int] = field(default_factory=set)


class MarkSweepHeap:
    """Stop-the-World Mark-and-Sweep collector scanning the entire heap on GC."""

    def __init__(self, gc_threshold: int = 400) -> None:
        self.gc_threshold = gc_threshold
        self.objects: Dict[int, HeapObject] = {}
        self.roots: Set[int] = set()
        self.next_id = 1
        self.pause_work_units: List[int] = []
        self.total_reclaimed = 0
        self.collections = 0

    def allocate(self, size: int = 1, is_root: bool = False) -> int:
        if len(self.objects) >= self.gc_threshold:
            self.collect()
        oid = self.next_id
        self.next_id += 1
        self.objects[oid] = HeapObject(obj_id=oid, size=size, gen=0)
        if is_root:
            self.roots.add(oid)
        return oid

    def add_ref(self, src: int, dst: int) -> None:
        if src in self.objects and dst in self.objects:
            self.objects[src].refs.add(dst)

    def remove_root(self, oid: int) -> None:
        self.roots.discard(oid)

    def collect(self) -> int:
        self.collections += 1
        marked: Set[int] = set()
        worklist = [r for r in self.roots if r in self.objects]
        work = 0
        while worklist:
            cur = worklist.pop()
            if cur in marked or cur not in self.objects:
                continue
            marked.add(cur)
            work += 1
            for ref in self.objects[cur].refs:
                if ref not in marked and ref in self.objects:
                    worklist.append(ref)

        dead = [oid for oid in self.objects if oid not in marked]
        work += len(self.objects)  # Sweep phase scans all heap slots
        for oid in dead:
            del self.objects[oid]
        self.total_reclaimed += len(dead)
        self.pause_work_units.append(work)
        return len(dead)


class GenerationalHeap:
    """Two-generation collector (Nursery + Old Gen) with write-barrier remembered set."""

    def __init__(
        self,
        nursery_limit: int = 120,
        old_limit: int = 600,
        promotion_age: int = 2,
    ) -> None:
        self.nursery_limit = nursery_limit
        self.old_limit = old_limit
        self.promotion_age = promotion_age
        self.objects: Dict[int, HeapObject] = {}
        self.roots: Set[int] = set()
        self.remembered_set: Set[int] = set()  # old objects pointing into nursery
        self.next_id = 1
        self.minor_pauses: List[int] = []
        self.major_pauses: List[int] = []
        self.all_pauses: List[int] = []
        self.total_reclaimed = 0
        self.promotions = 0

    def _nursery_count(self) -> int:
        return sum(1 for o in self.objects.values() if o.gen == 0)

    def _old_count(self) -> int:
        return sum(1 for o in self.objects.values() if o.gen == 1)

    def allocate(self, size: int = 1, is_root: bool = False) -> int:
        if self._nursery_count() >= self.nursery_limit:
            self.minor_gc()
        if self._old_count() >= self.old_limit:
            self.major_gc()
        oid = self.next_id
        self.next_id += 1
        self.objects[oid] = HeapObject(obj_id=oid, size=size, gen=0)
        if is_root:
            self.roots.add(oid)
        return oid

    def add_ref(self, src: int, dst: int) -> None:
        if src in self.objects and dst in self.objects:
            self.objects[src].refs.add(dst)
            # Write barrier: record old -> young pointer
            if self.objects[src].gen == 1 and self.objects[dst].gen == 0:
                self.remembered_set.add(src)

    def remove_root(self, oid: int) -> None:
        self.roots.discard(oid)

    def minor_gc(self) -> int:
        """Scan only roots + remembered set to trace live nursery objects."""
        marked_young: Set[int] = set()
        worklist: List[int] = []
        work = 0

        for r in self.roots:
            if r in self.objects and self.objects[r].gen == 0:
                worklist.append(r)
        for old_id in list(self.remembered_set):
            if old_id not in self.objects:
                self.remembered_set.discard(old_id)
                continue
            work += 1
            still_has_young = False
            for ref in self.objects[old_id].refs:
                if ref in self.objects and self.objects[ref].gen == 0:
                    worklist.append(ref)
                    still_has_young = True
            if not still_has_young:
                self.remembered_set.discard(old_id)

        while worklist:
            cur = worklist.pop()
            if cur in marked_young or cur not in self.objects:
                continue
            if self.objects[cur].gen != 0:
                continue
            marked_young.add(cur)
            work += 1
            for ref in self.objects[cur].refs:
                if ref in self.objects and self.objects[ref].gen == 0 and ref not in marked_young:
                    worklist.append(ref)

        dead = [oid for oid, o in self.objects.items() if o.gen == 0 and oid not in marked_young]
        for oid in dead:
            del self.objects[oid]

        # Age surviving nursery objects and promote old survivors
        for oid in marked_young:
            obj = self.objects[oid]
            obj.age += 1
            if obj.age >= self.promotion_age:
                obj.gen = 1
                self.promotions += 1
                if any(r in self.objects and self.objects[r].gen == 0 for r in obj.refs):
                    self.remembered_set.add(oid)

        self.total_reclaimed += len(dead)
        self.minor_pauses.append(work)
        self.all_pauses.append(work)
        return len(dead)

    def major_gc(self) -> int:
        """Full-heap mark-and-sweep across both nursery and old generations."""
        marked: Set[int] = set()
        worklist = [r for r in self.roots if r in self.objects]
        work = 0
        while worklist:
            cur = worklist.pop()
            if cur in marked or cur not in self.objects:
                continue
            marked.add(cur)
            work += 1
            for ref in self.objects[cur].refs:
                if ref not in marked and ref in self.objects:
                    worklist.append(ref)

        dead = [oid for oid in self.objects if oid not in marked]
        work += len(self.objects)
        for oid in dead:
            del self.objects[oid]
            self.remembered_set.discard(oid)

        self.total_reclaimed += len(dead)
        self.major_pauses.append(work)
        self.all_pauses.append(work)
        return len(dead)


def _percentile(values: List[int], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, int(round((pct / 100.0) * (len(s) - 1))))
    return float(s[idx])


NURSERY_LIMIT = 120
OLD_LIMIT = 600


def run_workload(heap_kind: str, total_allocs: int = 3000, long_lived_ratio: float = 0.12, seed: int = 42) -> Dict[str, float]:
    rng = random.Random(seed)
    # Same total heap for both, or the smaller one would collect more often for that reason alone
    heap: MarkSweepHeap | GenerationalHeap
    if heap_kind == "mark_sweep":
        heap = MarkSweepHeap(gc_threshold=NURSERY_LIMIT + OLD_LIMIT)
    else:
        heap = GenerationalHeap(nursery_limit=NURSERY_LIMIT, old_limit=OLD_LIMIT)
    long_lived: List[int] = []
    short_window: List[int] = []

    for step in range(total_allocs):
        is_long = rng.random() < long_lived_ratio
        oid = heap.allocate(size=1, is_root=is_long)
        if is_long:
            if long_lived:
                heap.add_ref(long_lived[-1], oid)
            long_lived.append(oid)
            # Periodically drop oldest long-lived object to bound live set
            if len(long_lived) > 320:
                dropped = long_lived.pop(0)
                heap.remove_root(dropped)
        else:
            short_window.append(oid)
            if len(short_window) > 1 and rng.random() < 0.3:
                heap.add_ref(short_window[-2], oid)
            # Occasional old -> young reference to exercise write barrier
            if long_lived and rng.random() < 0.05:
                heap.add_ref(long_lived[rng.randrange(len(long_lived))], oid)
            if len(short_window) > 16:
                short_window.pop(0)

    pauses = heap.pause_work_units if isinstance(heap, MarkSweepHeap) else heap.all_pauses
    total_work = sum(pauses)
    return {
        "collector": heap_kind,
        "collections": float(len(pauses)),
        "major_collections": float(len(pauses) if isinstance(heap, MarkSweepHeap) else len(heap.major_pauses)),
        "avg_pause_work": round(total_work / max(len(pauses), 1), 2),
        "p95_pause_work": round(_percentile(pauses, 95), 2),
        "max_pause_work": float(max(pauses) if pauses else 0),
        "total_gc_work": float(total_work),
        "total_reclaimed": float(heap.total_reclaimed),
        "live_objects": float(len(heap.objects)),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    ms_res = run_workload("mark_sweep", total_allocs=3000, long_lived_ratio=0.12, seed=42)
    gen_res = run_workload("generational", total_allocs=3000, long_lived_ratio=0.12, seed=42)

    grouped_bar_chart(
        title="GC Pause Work Comparison: Mark-Sweep vs. Generational",
        subtitle="3,000 allocations under Weak Generational Hypothesis (88% short-lived objects)",
        categories=["Avg Pause Work", "p95 Pause Work", "Max Pause Work"],
        series=[
            ("Mark-and-Sweep", [ms_res["avg_pause_work"], ms_res["p95_pause_work"], ms_res["max_pause_work"]]),
            ("Generational (Nursery+Old)", [gen_res["avg_pause_work"], gen_res["p95_pause_work"], gen_res["max_pause_work"]]),
        ],
        y_label="Objects Traced / Swept per Pause (lower is better)",
        out_path=out_dir / "gc_pause_comparison.svg",
    )

    ratios = [0.05, 0.10, 0.20, 0.35, 0.50]
    ms_totals: List[float] = []
    gen_totals: List[float] = []
    for r in ratios:
        ms_totals.append(run_workload("mark_sweep", total_allocs=2500, long_lived_ratio=r, seed=42)["total_gc_work"])
        gen_totals.append(run_workload("generational", total_allocs=2500, long_lived_ratio=r, seed=42)["total_gc_work"])

    line_chart(
        title="Total GC Work vs. Long-Lived Object Survival Rate",
        subtitle="Generational GC excels when most objects die young; advantage narrows at high survival",
        x_labels=[f"{int(r * 100)}%" for r in ratios],
        series=[
            ("Mark-and-Sweep Total Work", ms_totals),
            ("Generational Total Work", gen_totals),
        ],
        y_label="Total GC Work Units (lower is better)",
        out_path=out_dir / "survival_rate_scaling.svg",
    )

    return {
        "baseline": {"mark_sweep": ms_res, "generational": gen_res},
        "survival_sweep": {
            "ratios": ratios,
            "mark_sweep_work": ms_totals,
            "generational_work": gen_totals,
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
