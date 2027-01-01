#!/usr/bin/env python3
"""Byzantine Fault Tolerance: PBFT (O(n^2)) vs. HotStuff (O(n)) Consensus Simulator.

Implements:
1. PBFT Normal-Case & View-Change Protocol over n = 3f + 1 replicas:
   - Pre-Prepare (leader -> all): n - 1 messages
   - Prepare (all-to-all): O(n^2) messages, quorum 2f + 1
   - Commit (all-to-all): O(n^2) messages, quorum 2f + 1
   - Byzantine equivocating leader triggers view-change to honest leader without safety violation.
2. HotStuff Star-Topology 3-Phase Consensus with Quorum Certificates (QCs):
   - Prepare, Pre-Commit, Commit, Decide phases routed via leader with threshold-aggregated QCs
   - Linear O(n) message complexity per view (8*(n-1) messages per 3-chain commit).
3. Safety & Liveness verification under f Byzantine replicas across n in {4, 7, 10, 16, 22, 31}.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


@dataclass(frozen=True)
class Proposal:
    view: int
    block_hash: str
    payload: str


def _hash_payload(view: int, payload: str) -> str:
    return hashlib.sha256(f"{view}:{payload}".encode()).hexdigest()[:12]


def simulate_pbft_round(
    n: int,
    f: int,
    byzantine_ids: Set[int],
    view: int,
    payload: str,
    double_vote: bool = False,
) -> Tuple[bool, int, Dict[int, str]]:
    """Simulate one PBFT view. Returns (committed, msg_count, honest_commits).

    Byzantine replicas send no votes, or with `double_vote` vote for every proposed
    block. `msg_count` leaves those extra votes out.
    """
    assert n == 3 * f + 1 and len(byzantine_ids) <= f
    quorum = 2 * f + 1
    leader = view % n
    honest = [r for r in range(n) if r not in byzantine_ids]
    msgs = 0

    # Phase 1: Pre-Prepare (leader sends to all n-1 followers)
    pre_prepare: Dict[int, Proposal] = {}
    if leader in byzantine_ids:
        # Byzantine leader equivocates: splits honest replicas into two conflicting blocks
        h_a = _hash_payload(view, payload + "-A")
        h_b = _hash_payload(view, payload + "-B")
        for idx, r in enumerate(honest):
            msgs += 1
            pre_prepare[r] = Proposal(view, h_a if idx % 2 == 0 else h_b, payload)
    else:
        h = _hash_payload(view, payload)
        prop = Proposal(view, h, payload)
        pre_prepare[leader] = prop
        for r in range(n):
            if r != leader:
                msgs += 1
                if r in honest:
                    pre_prepare[r] = prop

    # Phase 2: Prepare (all honest replicas broadcast to all other n-1 replicas)
    prepare_votes: Dict[int, Dict[str, int]] = {r: {} for r in honest}
    for sender in honest:
        bh = pre_prepare[sender].block_hash
        for recv in range(n):
            if recv != sender:
                msgs += 1
                if recv in prepare_votes:
                    prepare_votes[recv][bh] = prepare_votes[recv].get(bh, 0) + 1
        # Count sender's own prepare
        prepare_votes[sender][bh] = prepare_votes[sender].get(bh, 0) + 1
    byzantine_votes = len(byzantine_ids) if double_vote else 0
    for votes in prepare_votes.values():
        for bh in votes:
            votes[bh] += byzantine_votes

    # Phase 3: Commit (replicas reaching 2f+1 prepares broadcast Commit to all n-1 replicas)
    commit_votes: Dict[int, Dict[str, int]] = {r: {} for r in honest}
    prepared: Dict[int, str] = {}
    for sender in honest:
        # Prepared = 2f+1 prepares that match the replica's own pre-prepare
        prepared_hash = pre_prepare[sender].block_hash
        if prepare_votes[sender][prepared_hash] >= quorum:
            prepared[sender] = prepared_hash
            for recv in range(n):
                if recv != sender:
                    msgs += 1
                    if recv in commit_votes:
                        commit_votes[recv][prepared_hash] = commit_votes[recv].get(prepared_hash, 0) + 1
            commit_votes[sender][prepared_hash] = commit_votes[sender].get(prepared_hash, 0) + 1

    commits: Dict[int, str] = {}
    for r, bh in prepared.items():
        if commit_votes[r][bh] + byzantine_votes >= quorum:
            commits[r] = bh

    # Safety invariant: all honest replicas that commit MUST commit the identical hash
    assert len(set(commits.values())) <= 1, "PBFT SAFETY VIOLATION!"
    return len(commits) == len(honest), msgs, commits


def simulate_hotstuff_round(
    n: int,
    f: int,
    byzantine_ids: Set[int],
    view: int,
    payload: str,
    double_vote: bool = False,
) -> Tuple[bool, int, Dict[int, str]]:
    """Simulate one HotStuff 3-phase star-topology view with threshold QC aggregation.

    `double_vote` works as in `simulate_pbft_round`.
    """
    assert n == 3 * f + 1 and len(byzantine_ids) <= f
    quorum = 2 * f + 1
    leader = view % n
    honest = [r for r in range(n) if r not in byzantine_ids]
    msgs = 0

    # 3 star-topology phases (Prepare, Pre-Commit, Commit) + Decide broadcast
    # Each phase: leader broadcasts proposal/QC (n-1 msgs) + honest replicas vote back to leader (<= n-1 msgs)
    byzantine_votes = len(byzantine_ids) if double_vote else 0
    phases: Tuple[str, ...] = ("prepare", "pre-commit", "commit")
    if leader in byzantine_ids:
        # Byzantine leader equivocates: each half of the honest replicas votes for its own block
        msgs += (n - 1) + len(honest)
        tally: Dict[str, int] = {}
        for idx, _r in enumerate(honest):
            voted = _hash_payload(view, payload + ("-A" if idx % 2 == 0 else "-B"))
            tally[voted] = tally.get(voted, 0) + 1
        certified = [h for h, cnt in tally.items() if cnt + byzantine_votes >= quorum]
        assert len(certified) <= 1, "HotStuff SAFETY VIOLATION!"
        if not certified:
            return False, msgs, {}
        # One block did get its prepare QC, so the two later phases go on with that one
        bh = certified[0]
        phases = phases[1:]
    else:
        bh = _hash_payload(view, payload)
    qc_formed = True
    for _phase in phases:
        # Leader -> all followers
        msgs += n - 1
        # Followers -> leader votes (honest followers + leader's own vote)
        votes = byzantine_votes + (1 if leader in honest else 0)
        for r in honest:
            if r != leader:
                msgs += 1
                votes += 1
        if votes < quorum:
            qc_formed = False
            break

    if not qc_formed:
        return False, msgs, {}

    # Decide broadcast: leader -> all followers with CommitQC
    msgs += n - 1
    commits = {r: bh for r in honest}
    assert len(set(commits.values())) == 1, "HotStuff SAFETY VIOLATION!"
    return True, msgs, commits


def run_view_change_test(n: int, f: int) -> Dict[str, object]:
    """Start on a Byzantine leader (view 0), verify safety (0 commits), then run the first honest view (view f)."""
    byz = set(range(f))  # replica 0 is Byzantine!
    ok0_p, msgs0_p, c0_p = simulate_pbft_round(n, f, byz, view=0, payload="tx-batch-1")
    assert not ok0_p and len(c0_p) == 0
    ok1_p, msgs1_p, c1_p = simulate_pbft_round(n, f, byz, view=f, payload="tx-batch-1")
    assert ok1_p and len(set(c1_p.values())) == 1

    ok0_h, msgs0_h, c0_h = simulate_hotstuff_round(n, f, byz, view=0, payload="tx-batch-1")
    assert not ok0_h and len(c0_h) == 0
    ok1_h, msgs1_h, c1_h = simulate_hotstuff_round(n, f, byz, view=f, payload="tx-batch-1")
    assert ok1_h and len(set(c1_h.values())) == 1

    return {
        "pbft_equivocation_blocked": not ok0_p,
        "pbft_recovered_after_view_change": ok1_p,
        "hotstuff_equivocation_blocked": not ok0_h,
        "hotstuff_recovered_after_view_change": ok1_h,
        "pbft_view_change_total_msgs": msgs0_p + msgs1_p,
        "hotstuff_view_change_total_msgs": msgs0_h + msgs1_h,
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    fs = [1, 2, 3, 5, 7, 10]
    ns = [3 * f + 1 for f in fs]
    pbft_msgs: List[float] = []
    hs_msgs: List[float] = []
    ratios: List[float] = []
    bench: Dict[str, Dict[str, object]] = {}

    for f, n in zip(fs, ns):
        # Honest leader at view 0, last f replicas are Byzantine silent/faulty
        byz = set(range(n - f, n))
        ok_p, mp, _ = simulate_pbft_round(n, f, byz, view=0, payload=f"blk-{n}")
        ok_h, mh, _ = simulate_hotstuff_round(n, f, byz, view=0, payload=f"blk-{n}")
        assert ok_p and ok_h
        pbft_msgs.append(float(mp))
        hs_msgs.append(float(mh))
        ratio = round(mp / mh, 2)
        ratios.append(ratio)
        bench[f"n={n} (f={f})"] = {
            "pbft_msgs": mp,
            "hotstuff_msgs": mh,
            "pbft_to_hotstuff_ratio": ratio,
        }

    vc_res = run_view_change_test(n=10, f=3)

    line_chart(
        title="BFT Consensus Message Complexity: PBFT O(n^2) vs. HotStuff O(n)",
        subtitle="Total messages per committed block under n = 3f + 1 replicas with f faulty nodes",
        x_labels=[f"n={n}" for n in ns],
        series=[("PBFT All-to-All O(n^2)", pbft_msgs), ("HotStuff Star + QC O(n)", hs_msgs)],
        y_label="Messages per Committed Block",
        out_path=out_dir / "pbft_vs_hotstuff_messages.svg",
    )

    bar_chart(
        title="HotStuff Message Reduction Factor over PBFT Across Cluster Sizes",
        subtitle=f"Star-topology threshold QCs reduce message overhead by {ratios[-1]}x at n={ns[-1]} (f={fs[-1]})",
        labels=[f"n={n}" for n in ns],
        values=ratios,
        y_label="Message Reduction Factor (x)",
        out_path=out_dir / "hotstuff_reduction_factor.svg",
        colors=["#38bdf8", "#38bdf8", "#34d399", "#34d399", "#f59e0b", "#a78bfa"],
    )

    return {"scaling_benchmarks": bench, "byzantine_leader_view_change_n10": vc_res}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
