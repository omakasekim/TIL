#!/usr/bin/env python3
"""Masters-Y1 Module 12: Distributed Transactions — 2PC, 3PC & Saga Pattern.

Implements full state-machine simulators for three distributed transaction protocols:
1. Two-Phase Commit (2PC): Prepare -> Commit/Abort. Strong atomicity, 2 RTTs,
   blocks participants in UNCERTAIN state if coordinator crashes after Prepare.
2. Three-Phase Commit (3PC): CanCommit -> PreCommit -> DoCommit. 3 RTTs,
   eliminates coordinator-crash blocking under fail-stop (non-partition) faults.
3. Orchestrated Saga Pattern: Executes local sub-transactions T1..Tk with zero
   distributed locks; on failure at step j, runs compensating actions C(j-1)..C1.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass
class Participant:
    pid: int
    state: str = "INIT"  # INIT, UNCERTAIN, PRECOMMIT, COMMITTED, ABORTED, COMPENSATED
    will_vote_yes: bool = True
    lock_held: bool = False
    applied_value: int = 0


@dataclass
class TxResult:
    protocol: str
    outcome: str  # COMMITTED, ABORTED, BLOCKED, COMPENSATED
    rtts: int
    messages: int
    blocked_participants: int
    compensations_run: int = 0


def run_2pc(
    num_participants: int,
    abort_ids: Optional[set[int]] = None,
    coord_crash_after_prepare: bool = False,
) -> TxResult:
    abort_ids = abort_ids or set()
    parts = [Participant(i, will_vote_yes=(i not in abort_ids)) for i in range(num_participants)]
    msgs = 0
    rtts = 0

    # Phase 1: Prepare
    rtts += 1
    all_yes = True
    for p in parts:
        msgs += 1  # Prepare
        if p.will_vote_yes:
            p.state = "UNCERTAIN"
            p.lock_held = True
            msgs += 1  # Vote-Commit
        else:
            p.state = "ABORTED"
            all_yes = False
            msgs += 1  # Vote-Abort

    if coord_crash_after_prepare:
        blocked = sum(1 for p in parts if p.state == "UNCERTAIN" and p.lock_held)
        # If every participant voted No, each one has already aborted on its own
        return TxResult("2PC", "BLOCKED" if blocked else "ABORTED", rtts, msgs, blocked)

    # Phase 2: Global Commit or Abort
    rtts += 1
    decision = "COMMITTED" if all_yes else "ABORTED"
    for p in parts:
        msgs += 1  # Decision
        p.state = decision
        p.lock_held = False
        if decision == "COMMITTED":
            p.applied_value = 1
        msgs += 1  # ACK

    return TxResult("2PC", decision, rtts, msgs, 0)


def run_3pc(
    num_participants: int,
    abort_ids: Optional[set[int]] = None,
    coord_crash_after_precommit: bool = False,
) -> TxResult:
    abort_ids = abort_ids or set()
    parts = [Participant(i, will_vote_yes=(i not in abort_ids)) for i in range(num_participants)]
    msgs = 0
    rtts = 0

    # Phase 1: CanCommit?
    rtts += 1
    all_yes = True
    for p in parts:
        msgs += 1
        if p.will_vote_yes:
            p.state = "UNCERTAIN"
            p.lock_held = True
        else:
            p.state = "ABORTED"
            all_yes = False
        msgs += 1

    if not all_yes:
        rtts += 1
        for p in parts:
            msgs += 2
            p.state = "ABORTED"
            p.lock_held = False
        return TxResult("3PC", "ABORTED", rtts, msgs, 0)

    # Phase 2: PreCommit
    rtts += 1
    for p in parts:
        msgs += 1
        p.state = "PRECOMMIT"
        msgs += 1  # ACK

    if coord_crash_after_precommit:
        # In 3PC, a new coordinator sees participants in PRECOMMIT -> safely commits without blocking!
        rtts += 1
        for p in parts:
            msgs += 2
            p.state = "COMMITTED"
            p.lock_held = False
            p.applied_value = 1
        return TxResult("3PC", "COMMITTED", rtts, msgs, 0)

    # Phase 3: DoCommit
    rtts += 1
    for p in parts:
        msgs += 2
        p.state = "COMMITTED"
        p.lock_held = False
        p.applied_value = 1

    return TxResult("3PC", "COMMITTED", rtts, msgs, 0)


def run_saga(
    num_steps: int,
    fail_at_step: Optional[int] = None,
) -> TxResult:
    """Orchestrated Saga: sequential local commits with reverse compensations on failure.

    `fail_at_step` counts from 0, so step 5 is the sixth sub-transaction, T6.
    """
    parts = [Participant(i) for i in range(num_steps)]
    msgs = 0
    rtts = 0
    executed: List[Participant] = []

    for i, p in enumerate(parts):
        rtts += 1
        msgs += 2  # Execute T_i + Reply
        if fail_at_step is not None and i == fail_at_step:
            p.state = "ABORTED"
            # Run compensating transactions C(i-1) .. C(0)
            comps = 0
            for prev in reversed(executed):
                rtts += 1
                msgs += 2  # Compensate + ACK
                prev.applied_value = 0
                prev.state = "COMPENSATED"
                comps += 1
            return TxResult("Saga", "COMPENSATED", rtts, msgs, 0, compensations_run=comps)
        p.state = "COMMITTED"
        p.applied_value = 1
        executed.append(p)

    return TxResult("Saga", "COMMITTED", rtts, msgs, 0)


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    counts = [3, 5, 8]
    m_2pc, m_3pc, m_saga = [], [], []
    msg_table: Dict[str, Dict[str, int]] = {}

    for k in counts:
        r2 = run_2pc(k)
        r3 = run_3pc(k)
        rs = run_saga(k)
        m_2pc.append(float(r2.messages))
        m_3pc.append(float(r3.messages))
        m_saga.append(float(rs.messages))
        msg_table[f"{k}_participants"] = {
            "2pc_msgs": r2.messages,
            "3pc_msgs": r3.messages,
            "saga_msgs": rs.messages,
            "2pc_rtts": r2.rtts,
            "3pc_rtts": r3.rtts,
            "saga_rtts": rs.rtts,
        }

    grouped_bar_chart(
        title="Distributed Transaction Message Complexity: 2PC vs. 3PC vs. Saga",
        subtitle="Happy-path protocol messages across 3, 5, and 8 participating services",
        categories=[f"{k} Services" for k in counts],
        series=[
            ("2PC (4N msgs)", m_2pc),
            ("3PC (6N msgs)", m_3pc),
            ("Saga (2N msgs)", m_saga),
        ],
        y_label="Total Messages",
        out_path=out_dir / "distributed_tx_messages.svg",
    )

    # Coordinator crash / failure handling comparison (8 participants)
    crash_2pc = run_2pc(8, coord_crash_after_prepare=True)
    crash_3pc = run_3pc(8, coord_crash_after_precommit=True)
    fail_saga = run_saga(8, fail_at_step=5)

    bar_chart(
        title="Participants Blocked Holding Locks on Coordinator Crash (8-Node Tx)",
        subtitle="2PC blocks all 8 uncertain participants; 3PC & Saga release locks without blocking",
        labels=["2PC (Coord Crash)", "3PC (Coord Crash)", "Saga (T6 Fails)"],
        values=[
            float(crash_2pc.blocked_participants),
            float(crash_3pc.blocked_participants),
            float(fail_saga.blocked_participants),
        ],
        y_label="Blocked Participants",
        out_path=out_dir / "distributed_tx_blocking.svg",
        colors=["#f43f5e", "#34d399", "#38bdf8"],
    )

    return {
        "happy_path": msg_table,
        "fault_injection_8_nodes": {
            "2pc_crash": {"outcome": crash_2pc.outcome, "blocked": crash_2pc.blocked_participants},
            "3pc_crash": {"outcome": crash_3pc.outcome, "blocked": crash_3pc.blocked_participants},
            "saga_fail_step5": {
                "outcome": fail_saga.outcome,
                "blocked": fail_saga.blocked_participants,
                "compensations_run": fail_saga.compensations_run,
            },
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
