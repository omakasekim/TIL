#!/usr/bin/env python3
"""Master's Year 2: Formal Methods — Explicit-State TLA+ Model Checking (BFS & Symmetry Reduction).

Implements a TLC-style explicit-state BFS model checker over finite-state
concurrent protocol specifications:
1. Broken Flag-Only Mutex (missing turn tie-breaker):
   - Model checker discovers the exact shortest safety counterexample violating
     `MutualExclusion` (both processes in Critical Section simultaneously).
2. Peterson's 2-Process Mutual Exclusion Algorithm:
   - Exhaustively verifies 100% of reachable states satisfy `MutualExclusion`
     and `NoDeadlock` (0 invariant violations).
3. N-Process Spinlock / Mutex Protocol with Symmetry Reduction:
   - Compares full explicit-state BFS vs. Symmetry-Reduced BFS (canonicalizing
     indistinguishable process tuples by sorting) across N in {2, 3, 4, 5}
     processes, quantifying exponential state-space compression up to N!.
"""

from __future__ import annotations

import json
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

# Process PCs: 0=Idle, 1=Want, 2=SetTurn/Wait, 3=CriticalSection


@dataclass
class CheckResult:
    protocol: str
    invariant_holds: bool
    states_explored: int
    transitions_explored: int
    counterexample_len: int
    counterexample: List[str]
    deadlock_states: int = 0  # reachable states with no successor


def bfs_model_check(
    protocol: str,
    init_state: Tuple[object, ...],
    next_states_fn: Callable[[Tuple[object, ...]], List[Tuple[str, Tuple[object, ...]]]],
    invariant_fn: Callable[[Tuple[object, ...]], bool],
    canonicalize_fn: Optional[Callable[[Tuple[object, ...]], Tuple[object, ...]]] = None,
) -> CheckResult:
    """TLC-style BFS state-space explorer with shortest counterexample reconstruction."""
    canon = canonicalize_fn or (lambda s: s)
    start_key = canon(init_state)
    visited: Set[Tuple[object, ...]] = {start_key}
    # canonical key -> (parent key, action, concrete state that action led to)
    parent: Dict[Tuple[object, ...], Tuple[Optional[Tuple[object, ...]], str, Tuple[object, ...]]] = {
        start_key: (None, "INIT", init_state)
    }
    queue: deque[Tuple[object, ...]] = deque([init_state])
    transitions = 0
    deadlocks = 0

    while queue:
        state = queue.popleft()
        s_key = canon(state)
        if not invariant_fn(state):
            trace: List[str] = []
            cur: Optional[Tuple[object, ...]] = s_key
            while cur is not None:
                prev, action, reached = parent[cur]
                trace.append(f"{action} -> {reached}")
                cur = prev
            trace.reverse()
            return CheckResult(protocol, False, len(visited), transitions, len(trace) - 1, trace, deadlocks)

        successors = next_states_fn(state)
        if not successors:
            deadlocks += 1
        for action, nxt in successors:
            transitions += 1
            n_key = canon(nxt)
            if n_key not in visited:
                visited.add(n_key)
                parent[n_key] = (s_key, action, nxt)
                queue.append(nxt)

    return CheckResult(protocol, True, len(visited), transitions, 0, [], deadlocks)


# ---------------------------------------------------------------------------
# 1. Broken Flag-Only Mutex vs. Correct Peterson's 2-Process Mutex
# ---------------------------------------------------------------------------

def broken_mutex_next(state: Tuple[object, ...]) -> List[Tuple[str, Tuple[object, ...]]]:
    # State: (pc0, pc1, flag0, flag1)
    # Bug: checks other flag BEFORE setting own flag -> both enter CS!
    pc0, pc1, f0, f1 = state  # type: ignore[misc]
    out: List[Tuple[str, Tuple[object, ...]]] = []
    # Process 0
    if pc0 == 0:
        if not f1:
            out.append(("P0_check_f1_false", (1, pc1, f0, f1)))
    elif pc0 == 1:
        out.append(("P0_set_flag_and_enter_CS", (3, pc1, True, f1)))
    elif pc0 == 3:
        out.append(("P0_exit_CS", (0, pc1, False, f1)))
    # Process 1
    if pc1 == 0:
        if not f0:
            out.append(("P1_check_f0_false", (pc0, 1, f0, f1)))
    elif pc1 == 1:
        out.append(("P1_set_flag_and_enter_CS", (pc0, 3, f0, True)))
    elif pc1 == 3:
        out.append(("P1_exit_CS", (pc0, 0, f0, False)))
    return out


def peterson_next(state: Tuple[object, ...]) -> List[Tuple[str, Tuple[object, ...]]]:
    # State: (pc0, pc1, flag0, flag1, turn)
    pc0, pc1, f0, f1, turn = state  # type: ignore[misc]
    out: List[Tuple[str, Tuple[object, ...]]] = []
    # Process 0
    if pc0 == 0:
        out.append(("P0_set_flag", (1, pc1, True, f1, turn)))
    elif pc0 == 1:
        out.append(("P0_set_turn_1", (2, pc1, f0, f1, 1)))
    elif pc0 == 2:
        if (not f1) or (turn == 0):
            out.append(("P0_enter_CS", (3, pc1, f0, f1, turn)))
    elif pc0 == 3:
        out.append(("P0_exit_CS", (0, pc1, False, f1, turn)))
    # Process 1
    if pc1 == 0:
        out.append(("P1_set_flag", (pc0, 1, f0, True, turn)))
    elif pc1 == 1:
        out.append(("P1_set_turn_0", (pc0, 2, f0, f1, 0)))
    elif pc1 == 2:
        if (not f0) or (turn == 1):
            out.append(("P1_enter_CS", (pc0, 3, f0, f1, turn)))
    elif pc1 == 3:
        out.append(("P1_exit_CS", (pc0, 0, f0, False, turn)))
    return out


# ---------------------------------------------------------------------------
# 2. N-Process Spinlock Protocol (Full BFS vs. Symmetry Reduction)
# ---------------------------------------------------------------------------

def nproc_lock_next(state: Tuple[object, ...]) -> List[Tuple[str, Tuple[object, ...]]]:
    # State: (lock_held: bool, pcs: tuple[int, ...])
    # Each process: 0=Idle, 1=Trying, 2=Critical, 3=Cleanup
    lock_held: bool = state[0]  # type: ignore[assignment]
    pcs: Tuple[int, ...] = state[1]  # type: ignore[assignment]
    out: List[Tuple[str, Tuple[object, ...]]] = []
    for i, pc in enumerate(pcs):
        if pc == 0:
            nxt = pcs[:i] + (1,) + pcs[i + 1 :]
            out.append((f"P{i}_try", (lock_held, nxt)))
        elif pc == 1 and not lock_held:
            nxt = pcs[:i] + (2,) + pcs[i + 1 :]
            out.append((f"P{i}_acquire", (True, nxt)))
        elif pc == 2:
            nxt = pcs[:i] + (3,) + pcs[i + 1 :]
            out.append((f"P{i}_work_done", (True, nxt)))
        elif pc == 3:
            nxt = pcs[:i] + (0,) + pcs[i + 1 :]
            out.append((f"P{i}_release", (False, nxt)))
    return out


def nproc_mutex_inv(state: Tuple[object, ...]) -> bool:
    pcs: Tuple[int, ...] = state[1]  # type: ignore[assignment]
    in_cs = sum(1 for pc in pcs if pc in (2, 3))
    return in_cs <= 1


def nproc_symmetry_canon(state: Tuple[object, ...]) -> Tuple[object, ...]:
    lock_held, pcs = state
    return (lock_held, tuple(sorted(pcs)))  # type: ignore[arg-type]


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    broken = bfs_model_check(
        "Broken Flag Mutex",
        (0, 0, False, False),
        broken_mutex_next,
        lambda s: not (s[0] == 3 and s[1] == 3),
    )
    peterson = bfs_model_check(
        "Peterson 2-Process Mutex",
        (0, 0, False, False, 0),
        peterson_next,
        lambda s: not (s[0] == 3 and s[1] == 3),
    )

    proc_counts = [2, 3, 4, 5]
    full_states: List[float] = []
    sym_states: List[float] = []
    sym_table: Dict[str, Dict[str, float]] = {}

    for p in proc_counts:
        init = (False, tuple([0] * p))
        r_full = bfs_model_check(f"Lock-{p}-Full", init, nproc_lock_next, nproc_mutex_inv, None)
        r_sym = bfs_model_check(f"Lock-{p}-Sym", init, nproc_lock_next, nproc_mutex_inv, nproc_symmetry_canon)
        assert r_full.invariant_holds and r_sym.invariant_holds
        full_states.append(float(r_full.states_explored))
        sym_states.append(float(r_sym.states_explored))
        sym_table[f"P={p}"] = {
            "full_bfs_states": float(r_full.states_explored),
            "symmetry_reduced_states": float(r_sym.states_explored),
            "reduction_x": round(r_full.states_explored / max(r_sym.states_explored, 1), 2),
        }

    line_chart(
        title="Explicit-State Space Explosion: Full BFS vs. Symmetry Reduction",
        subtitle="N-process mutual exclusion protocol (P=2..5): canonicalizing symmetric PIDs collapses states",
        x_labels=[f"P={p}" for p in proc_counts],
        series=[
            ("Full Explicit BFS States", full_states),
            ("Symmetry-Reduced States", sym_states),
        ],
        y_label="Reachable States Explored",
        out_path=out_dir / "tla_symmetry_reduction.svg",
    )

    bar_chart(
        title="Model Checking Outcomes: Broken Mutex vs. Verified Peterson's Algorithm",
        subtitle=f"Broken mutex fails in {broken.counterexample_len} steps; Peterson verified across all {peterson.states_explored} states",
        labels=["Broken Mutex (States to Bug)", "Peterson Mutex (All States Verified)"],
        values=[float(broken.states_explored), float(peterson.states_explored)],
        y_label="States Explored",
        out_path=out_dir / "tla_verification_summary.svg",
        colors=["#f43f5e", "#34d399"],
    )

    return {
        "broken_mutex": {
            "invariant_holds": broken.invariant_holds,
            "states_explored": broken.states_explored,
            "counterexample_steps": broken.counterexample_len,
            "counterexample": broken.counterexample,
        },
        "peterson_mutex": {
            "invariant_holds": peterson.invariant_holds,
            "states_explored": peterson.states_explored,
            "transitions_explored": peterson.transitions_explored,
            "deadlock_states": peterson.deadlock_states,
        },
        "symmetry_reduction": sym_table,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
