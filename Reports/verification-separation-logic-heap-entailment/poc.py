#!/usr/bin/env python3
"""PhD Year 2: Separation Logic Symbolic Heap Entailment & Frame Inference.

Implements a Smallfoot-style symbolic heap prover for Separation Logic:
- Symbolic Heap: Pi | Sigma
  - Pure formulas (Pi): equalities (x = y) and disequalities (x != y), with 'nil'
  - Spatial formulas (Sigma): emp, points-to (x |-> y), acyclic list segment ls(x, y)
- Entailment & Frame Inference: Pi1 | Sigma1 |- Pi2 | Sigma2 * ?F
  - Union-Find congruence closure for pure equalities
  - Unsatisfiability detection (x != x, nil |-> _, alias collision x |-> _ * x |-> _)
  - Points-to matching, list-segment matching, empty-ls folding/unfolding,
    and inductive cons-rule: x != y & x |-> z * ls(z, y) |- ls(x, y)
- Symbolic execution of `free`, which rejects double frees and unallocated pointers
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

NIL = "nil"


@dataclass(frozen=True)
class PointsTo:
    src: str
    dst: str

    def __str__(self) -> str:
        return f"{self.src} |-> {self.dst}"


@dataclass(frozen=True)
class ListSeg:
    src: str
    dst: str

    def __str__(self) -> str:
        return f"ls({self.src}, {self.dst})"


SpatialAtom = PointsTo | ListSeg


@dataclass(frozen=True)
class SymbolicHeap:
    eqs: Tuple[Tuple[str, str], ...] = ()
    neqs: Tuple[Tuple[str, str], ...] = ()
    spatial: Tuple[SpatialAtom, ...] = ()


class UnionFind:
    def __init__(self) -> None:
        self.parent: Dict[str, str] = {}

    def find(self, x: str) -> str:
        if x not in self.parent:
            self.parent[x] = x
            return x
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        # Always keep NIL as canonical representative if present
        if rb == NIL:
            ra, rb = rb, ra
        elif ra != NIL and rb < ra:
            ra, rb = rb, ra
        self.parent[rb] = ra


def _pair(a: str, b: str) -> Tuple[str, str]:
    return (min(a, b), max(a, b))


def _allocation_facts(
    neqs: Set[Tuple[str, str]], spatial: Sequence[SpatialAtom]
) -> Tuple[Set[Tuple[str, str]], List[int]]:
    """Return the disequalities the heap implies and the atoms known to own their source cell.

    x |-> _ owns x. ls(x, y) owns x once x != y is known, because an acyclic segment is
    empty exactly when x = y. Owned cells are not nil and differ pairwise, which may in
    turn show that further segments are non-empty.
    """
    implied = set(neqs)
    while True:
        owners = [
            idx
            for idx, atom in enumerate(spatial)
            if isinstance(atom, PointsTo) or _pair(atom.src, atom.dst) in implied
        ]
        facts = {_pair(spatial[i].src, NIL) for i in owners}
        facts |= {_pair(spatial[i].src, spatial[j].src) for i in owners for j in owners if i < j}
        if facts <= implied:
            return implied, owners
        implied |= facts


def canonicalize(heap: SymbolicHeap) -> Tuple[UnionFind, Set[Tuple[str, str]], List[SpatialAtom]]:
    """Rewrite the heap over class representatives and drop segments that must be empty.

    ls(x, x) is emp. If x is nil or owned by another atom, ls(x, y) can only be empty, so
    x = y holds as well.
    """
    uf = UnionFind()
    for a, b in heap.eqs:
        uf.union(a, b)
    while True:
        neqs = {_pair(uf.find(a), uf.find(b)) for a, b in heap.neqs}
        spatial: List[SpatialAtom] = []
        for atom in heap.spatial:
            src, dst = uf.find(atom.src), uf.find(atom.dst)
            if isinstance(atom, PointsTo):
                spatial.append(PointsTo(src, dst))
            elif src != dst:
                spatial.append(ListSeg(src, dst))
        _, owners = _allocation_facts(neqs, spatial)
        taken = {NIL} | {spatial[i].src for i in owners}
        empty = next((a for i, a in enumerate(spatial) if i not in owners and a.src in taken), None)
        if empty is None:
            return uf, neqs, spatial
        uf.union(empty.src, empty.dst)


def is_unsat(heap: SymbolicHeap) -> bool:
    """Detect pure or spatial contradictions in a symbolic heap."""
    _, neqs, spatial = canonicalize(heap)
    # Covers x != x, nil |-> _, and two atoms of the separating conjunction owning one cell
    implied, _ = _allocation_facts(neqs, spatial)
    return any(a == b for a, b in implied)


@dataclass
class EntailmentResult:
    valid: bool
    frame: Tuple[SpatialAtom, ...]
    steps: int
    reason: str


def infer_frame(lhs: SymbolicHeap, rhs: SymbolicHeap) -> EntailmentResult:
    """Prove LHS |- RHS * ?F and return the inferred spatial frame F if a proof is found.

    Uses backtracking proof search over Smallfoot subtraction & inductive ls rules. The rules
    are sound but do no case analysis, so a failure can also mean that no proof was found.
    """
    if is_unsat(lhs):
        return EntailmentResult(valid=True, frame=(), steps=1, reason="ex_falso_unsat_lhs")

    uf, lhs_neqs, lhs_spatial = canonicalize(lhs)

    # Pure side-conditions implied by LHS spatial heap (allocated cells are non-nil and distinct)
    implied_neqs, owners = _allocation_facts(lhs_neqs, lhs_spatial)

    # Check RHS pure obligations
    for a, b in rhs.eqs:
        if uf.find(a) != uf.find(b):
            return EntailmentResult(valid=False, frame=(), steps=1, reason=f"pure_eq_failed:{a}={b}")
    for a, b in rhs.neqs:
        ra, rb = uf.find(a), uf.find(b)
        if ra == rb or _pair(ra, rb) not in implied_neqs:
            return EntailmentResult(valid=False, frame=(), steps=1, reason=f"pure_neq_failed:{a}!={b}")

    rhs_spatial: List[SpatialAtom] = []
    for atom in rhs.spatial:
        if isinstance(atom, PointsTo):
            rhs_spatial.append(PointsTo(uf.find(atom.src), uf.find(atom.dst)))
        else:
            rhs_spatial.append(ListSeg(uf.find(atom.src), uf.find(atom.dst)))

    steps = 0

    def lies_outside(cell: str, segment: ListSeg) -> bool:
        """True iff `cell` cannot be one of the cells owned by `segment`, an atom of the LHS."""
        return cell == NIL or any(
            lhs_spatial[i].src == cell and lhs_spatial[i] is not segment for i in owners
        )

    def search(rem_lhs: Tuple[SpatialAtom, ...], rem_rhs: Tuple[SpatialAtom, ...]) -> Optional[Tuple[SpatialAtom, ...]]:
        nonlocal steps
        steps += 1

        if not rem_rhs:
            # Remaining LHS atoms form the inferred frame F!
            return rem_lhs

        goal = rem_rhs[0]
        rest_rhs = rem_rhs[1:]

        # Rule 1: Empty list segment ls(x, x) |- emp (always satisfied, consumes nothing)
        if isinstance(goal, ListSeg) and goal.src == goal.dst:
            res = search(rem_lhs, rest_rhs)
            if res is not None:
                return res

        # Rule 2: Exact match (PointsTo or ListSeg) in rem_lhs
        for idx, atom in enumerate(rem_lhs):
            if atom == goal:
                nxt_lhs = rem_lhs[:idx] + rem_lhs[idx + 1 :]
                res = search(nxt_lhs, rest_rhs)
                if res is not None:
                    return res

        # Rule 3: Inductive list-segment introduction (Cons):
        # If goal is ls(x, y), x != y and LHS has x |-> z, consume x |-> z and prove ls(z, y).
        # Without x != y the cells could form a cycle, which ls(x, x) = emp does not cover.
        if isinstance(goal, ListSeg):
            for idx, atom in enumerate(rem_lhs):
                if (
                    isinstance(atom, PointsTo)
                    and atom.src == goal.src
                    and _pair(goal.src, goal.dst) in implied_neqs
                ):
                    nxt_lhs = rem_lhs[:idx] + rem_lhs[idx + 1 :]
                    nxt_rhs = (ListSeg(atom.dst, goal.dst),) + rest_rhs
                    res = search(nxt_lhs, nxt_rhs)
                    if res is not None:
                        return res
                # Rule 4: List-segment transitivity / append:
                # If goal is ls(x, y) and LHS has ls(x, z), consume ls(x, z) and prove ls(z, y).
                # Sound only if y is not a cell inside ls(x, z), which would close a cycle.
                if (
                    isinstance(atom, ListSeg)
                    and atom.src == goal.src
                    and atom.dst != goal.src
                    and lies_outside(goal.dst, atom)
                ):
                    nxt_lhs = rem_lhs[:idx] + rem_lhs[idx + 1 :]
                    nxt_rhs = (ListSeg(atom.dst, goal.dst),) + rest_rhs
                    res = search(nxt_lhs, nxt_rhs)
                    if res is not None:
                        return res

        return None

    frame = search(tuple(lhs_spatial), tuple(rhs_spatial))
    if frame is not None:
        return EntailmentResult(valid=True, frame=frame, steps=steps, reason="proved")
    return EntailmentResult(valid=False, frame=(), steps=steps, reason="spatial_entailment_failed")


def verify_entailment_exact(lhs: SymbolicHeap, rhs: SymbolicHeap) -> EntailmentResult:
    """Strict entailment LHS |- RHS (requires inferred frame F to be empty)."""
    res = infer_frame(lhs, rhs)
    if res.valid and len(res.frame) == 0:
        return res
    if res.valid and len(res.frame) > 0:
        return EntailmentResult(valid=False, frame=res.frame, steps=res.steps, reason="non_empty_frame_leak")
    return res


def symbolic_exec_free(state: SymbolicHeap, var: str) -> Tuple[bool, SymbolicHeap]:
    """Execute `free(var)` using the Separation Logic Frame Rule:
    Spec: { var |-> _ } free(var) { emp }
    """
    uf, _, spatial = canonicalize(state)
    target = uf.find(var)
    for idx, atom in enumerate(spatial):
        if isinstance(atom, PointsTo) and atom.src == target:
            new_spatial = tuple(spatial[:idx] + spatial[idx + 1 :])
            return True, SymbolicHeap(eqs=state.eqs, neqs=state.neqs, spatial=new_spatial)
    return False, state  # Memory safety error: null deref / double free / unallocated!


def build_chain_heap(length: int, extra_frame_cells: int = 2) -> Tuple[SymbolicHeap, SymbolicHeap]:
    """Build LHS: x0 |-> x1 * x1 |-> x2 * ... * x_{k-1} |-> nil * frame_cells
    and RHS: ls(x0, nil) to benchmark inductive list-segment folding + frame inference.
    """
    atoms: List[SpatialAtom] = []
    for i in range(length):
        src = f"x{i}"
        dst = NIL if i == length - 1 else f"x{i + 1}"
        atoms.append(PointsTo(src, dst))
    for f in range(extra_frame_cells):
        atoms.append(PointsTo(f"f{f}", f"v{f}"))
    lhs = SymbolicHeap(spatial=tuple(atoms))
    rhs = SymbolicHeap(spatial=(ListSeg("x0", NIL),))
    return lhs, rhs


def run_benchmarks() -> Dict[str, object]:
    lengths = [2, 4, 8, 12, 16, 24]
    rows: List[Dict[str, object]] = []
    for k in lengths:
        lhs, rhs = build_chain_heap(length=k, extra_frame_cells=3)
        t0 = time.perf_counter()
        res = infer_frame(lhs, rhs)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert res.valid and len(res.frame) == 3

        # Also benchmark split-list append entailment: ls(x0, mid) * ls(mid, nil) |- ls(x0, nil)
        mid = f"x{k // 2}"
        lhs_append = SymbolicHeap(
            spatial=(ListSeg("x0", mid), ListSeg(mid, NIL), PointsTo("extra", "val"))
        )
        t1 = time.perf_counter()
        res_app = infer_frame(lhs_append, rhs)
        app_ms = (time.perf_counter() - t1) * 1000.0
        assert res_app.valid and len(res_app.frame) == 1

        rows.append(
            {
                "chain_len": k,
                "fold_steps": res.steps,
                "frame_atoms": len(res.frame),
                "fold_ms": round(elapsed_ms, 4),
                "append_steps": res_app.steps,
                "append_ms": round(app_ms, 4),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Separation Logic Entailment Proof Steps vs Linked-List Chain Length",
        subtitle="Inductive PointsTo-chain folding vs O(1) symbolic ls-segment append",
        x_labels=[f"len={r['chain_len']}" for r in rows],
        series=[
            ("Concrete Chain -> ls(x0, nil)", [float(r["fold_steps"]) for r in rows]),
            ("ls(x0,mid)*ls(mid,nil) -> ls(x0,nil)", [float(r["append_steps"]) for r in rows]),
        ],
        y_label="Proof Search Steps",
        out_path=charts_dir / "seplogic_entailment_steps.svg",
    )

    bar_chart(
        title="Frame Inference Latency across Heap Chain Sizes",
        subtitle="Smallfoot symbolic heap solver with 3-cell leftover frame extraction",
        labels=[f"len={r['chain_len']}" for r in rows],
        values=[float(r["fold_ms"]) for r in rows],
        y_label="Latency (ms)",
        out_path=charts_dir / "seplogic_frame_inference_ms.svg",
    )

    return {"chain_benchmarks": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
