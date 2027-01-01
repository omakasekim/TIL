#!/usr/bin/env python3
"""Masters-Y1 Module 07: Distributed Consensus — Single-Decree Paxos & Multi-Paxos.

Implements:
1. Single-Decree Synod Paxos (Phase 1a Prepare, 1b Promise, 2a Accept, 2b Accepted)
   with ballot ordering `(round, proposer_id)`, highest-accepted value adoption rule,
   quorum intersection, and crash fault tolerance (`2f + 1` acceptors).
2. Multi-Paxos replicated state machine: once a stable leader completes Phase 1
   once (Prepare across all future slots), subsequent log slots commit in 1 RTT
   (Phase 2 only), reducing message complexity by 50% compared to Basic Paxos.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

Ballot = Tuple[int, int]  # (round_number, proposer_id)


@dataclass
class AcceptorSlot:
    promised: Ballot = (0, 0)
    accepted_ballot: Optional[Ballot] = None
    accepted_value: Optional[str] = None


@dataclass
class Acceptor:
    node_id: int
    alive: bool = True
    slots: Dict[int, AcceptorSlot] = field(default_factory=dict)
    leader_promised: Ballot = (0, 0)

    def _slot(self, slot: int) -> AcceptorSlot:
        if slot not in self.slots:
            self.slots[slot] = AcceptorSlot()
        return self.slots[slot]

    def on_prepare(self, slot: int, ballot: Ballot) -> Tuple[bool, Optional[Ballot], Optional[str]]:
        if not self.alive:
            return False, None, None
        st = self._slot(slot)
        if ballot > st.promised:
            st.promised = ballot
            return True, st.accepted_ballot, st.accepted_value
        return False, st.accepted_ballot, st.accepted_value

    def on_accept(self, slot: int, ballot: Ballot, value: str) -> bool:
        if not self.alive:
            return False
        st = self._slot(slot)
        if ballot >= st.promised and ballot >= self.leader_promised:
            st.promised = ballot
            st.accepted_ballot = ballot
            st.accepted_value = value
            return True
        return False

    def on_leader_prepare(self, ballot: Ballot) -> Tuple[bool, Dict[int, Tuple[Ballot, str]]]:
        """Multi-Paxos Phase 1: promise ballot for all future slots at once."""
        if not self.alive:
            return False, {}
        if ballot > self.leader_promised:
            self.leader_promised = ballot
            accepted = {
                s: (st.accepted_ballot, st.accepted_value)
                for s, st in self.slots.items()
                if st.accepted_ballot is not None and st.accepted_value is not None
            }
            return True, accepted
        return False, {}


@dataclass
class PaxosCluster:
    num_nodes: int
    acceptors: List[Acceptor] = field(default_factory=list)
    total_messages: int = 0
    total_rtts: int = 0
    committed: Dict[int, str] = field(default_factory=dict)
    _round_counter: int = 0
    _active_leader: Optional[int] = None
    _leader_ballot: Optional[Ballot] = None
    _leader_values: Dict[int, str] = field(default_factory=dict)  # slot -> value sent under _leader_ballot

    def __post_init__(self) -> None:
        if not self.acceptors:
            self.acceptors = [Acceptor(node_id=i) for i in range(self.num_nodes)]

    @property
    def quorum(self) -> int:
        return self.num_nodes // 2 + 1

    def crash_nodes(self, node_ids: Set[int]) -> None:
        for a in self.acceptors:
            a.alive = a.node_id not in node_ids

    def next_ballot(self, proposer_id: int) -> Ballot:
        self._round_counter += 1
        return (self._round_counter, proposer_id)

    def propose_basic_paxos(self, slot: int, proposer_id: int, value: str) -> Optional[str]:
        """Run full 2-RTT Single-Decree Paxos for `slot`."""
        ballot = self.next_ballot(proposer_id)

        # Phase 1a -> 1b: Prepare / Promise
        self.total_rtts += 1
        promises = 0
        highest_ballot: Optional[Ballot] = None
        chosen_value = value
        for acc in self.acceptors:
            self.total_messages += 1  # Prepare
            ok, acc_b, acc_v = acc.on_prepare(slot, ballot)
            if acc.alive:
                self.total_messages += 1  # Promise/Nack
            if ok:
                promises += 1
                if acc_b is not None and acc_v is not None:
                    if highest_ballot is None or acc_b > highest_ballot:
                        highest_ballot = acc_b
                        chosen_value = acc_v

        if promises < self.quorum:
            return None

        # Phase 2a -> 2b: Accept / Accepted
        self.total_rtts += 1
        accepts = 0
        for acc in self.acceptors:
            self.total_messages += 1  # Accept
            ok = acc.on_accept(slot, ballot, chosen_value)
            if acc.alive:
                self.total_messages += 1  # Accepted/Nack
            if ok:
                accepts += 1

        if accepts >= self.quorum:
            if slot in self.committed and self.committed[slot] != chosen_value:
                raise AssertionError(f"Safety violation at slot {slot}: {self.committed[slot]} != {chosen_value}")
            self.committed[slot] = chosen_value
            return chosen_value
        return None

    def elect_multi_paxos_leader(self, leader_id: int) -> bool:
        """Run Phase 1 once for Multi-Paxos leader election. A crashed node cannot win."""
        if not self.acceptors[leader_id].alive:
            return False
        ballot = self.next_ballot(leader_id)
        self.total_rtts += 1
        promises = 0
        recovered: Dict[int, Tuple[Ballot, str]] = {}
        for acc in self.acceptors:
            self.total_messages += 1
            ok, acc_map = acc.on_leader_prepare(ballot)
            if acc.alive:
                self.total_messages += 1
            if ok:
                promises += 1
                for s, (ab, av) in acc_map.items():
                    if s not in recovered or ab > recovered[s][0]:
                        recovered[s] = (ab, av)
        if promises < self.quorum:
            return False
        self._active_leader = leader_id
        self._leader_ballot = ballot
        self._leader_values = {}
        # Replay any previously accepted slots under the new leader ballot
        for s, (_, av) in sorted(recovered.items()):
            self.propose_multi_paxos(s, av)
        return True

    def propose_multi_paxos(self, slot: int, value: str) -> Optional[str]:
        """Steady-state Multi-Paxos: skip Phase 1 and commit in 1 RTT.

        A ballot may carry only one value per slot, so a slot this leader already
        proposed keeps its first value, and that value is what gets returned. A
        crashed leader sends nothing and returns None.
        """
        if self._leader_ballot is None or self._active_leader is None:
            raise RuntimeError("No Multi-Paxos leader elected")
        if not self.acceptors[self._active_leader].alive:
            return None
        value = self._leader_values.setdefault(slot, value)
        self.total_rtts += 1
        accepts = 0
        for acc in self.acceptors:
            self.total_messages += 1
            ok = acc.on_accept(slot, self._leader_ballot, value)
            if acc.alive:
                self.total_messages += 1
            if ok:
                accepts += 1
        if accepts >= self.quorum:
            if slot in self.committed and self.committed[slot] != value:
                raise AssertionError(f"Multi-Paxos safety violation at slot {slot}")
            self.committed[slot] = value
            return value
        return None


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    cluster_sizes = [3, 5, 7]
    num_slots = 50
    basic_msgs, multi_msgs = [], []
    msg_table: Dict[str, Dict[str, float]] = {}

    for n in cluster_sizes:
        c_basic = PaxosCluster(num_nodes=n)
        for s in range(num_slots):
            res = c_basic.propose_basic_paxos(s, proposer_id=0, value=f"cmd-{s}")
            assert res == f"cmd-{s}"

        c_multi = PaxosCluster(num_nodes=n)
        assert c_multi.elect_multi_paxos_leader(leader_id=0)
        for s in range(num_slots):
            res = c_multi.propose_multi_paxos(s, f"cmd-{s}")
            assert res == f"cmd-{s}"

        b_per = round(c_basic.total_messages / num_slots, 2)
        m_per = round(c_multi.total_messages / num_slots, 2)
        basic_msgs.append(b_per)
        multi_msgs.append(m_per)
        msg_table[f"{n}_nodes"] = {
            "basic_paxos_msgs_per_slot": b_per,
            "multi_paxos_msgs_per_slot": m_per,
            "savings_pct": round((1.0 - m_per / b_per) * 100.0, 2),
        }

    grouped_bar_chart(
        title="Consensus Message Overhead: Basic Paxos vs. Multi-Paxos (50 Slots)",
        subtitle="Amortizing Phase 1 across a stable leader cuts steady-state messages by ~49%",
        categories=[f"{n} Nodes" for n in cluster_sizes],
        series=[
            ("Basic Paxos (msgs/slot)", basic_msgs),
            ("Multi-Paxos (msgs/slot)", multi_msgs),
        ],
        y_label="Messages per Committed Slot",
        out_path=out_dir / "paxos_messages_per_commit.svg",
    )

    # Compare total RTTs for 50 commits under 5 nodes:
    # Basic Paxos vs Multi-Paxos steady state vs Multi-Paxos with 1 mid-run leader failover
    c_b = PaxosCluster(num_nodes=5)
    for s in range(num_slots):
        c_b.propose_basic_paxos(s, 0, f"v-{s}")

    c_m = PaxosCluster(num_nodes=5)
    c_m.elect_multi_paxos_leader(0)
    for s in range(num_slots):
        c_m.propose_multi_paxos(s, f"v-{s}")

    c_f = PaxosCluster(num_nodes=5)
    c_f.elect_multi_paxos_leader(0)
    for s in range(25):
        c_f.propose_multi_paxos(s, f"v-{s}")
    c_f.crash_nodes({0})  # Old leader crashes; node 1 takes over
    assert c_f.elect_multi_paxos_leader(1)
    for s in range(25, num_slots):
        c_f.propose_multi_paxos(s, f"v-{s}")

    bar_chart(
        title="Total Consensus Round-Trips (RTTs) for 50 Replicated Log Entries (5 Nodes)",
        subtitle="Multi-Paxos halves commit latency; leader failover replays in-flight slots safely",
        labels=["Basic Paxos", "Multi-Paxos (Steady)", "Multi-Paxos (1 Failover)"],
        values=[float(c_b.total_rtts), float(c_m.total_rtts), float(c_f.total_rtts)],
        y_label="Total RTTs",
        out_path=out_dir / "paxos_latency_rtts.svg",
        colors=["#f43f5e", "#34d399", "#38bdf8"],
    )

    return {
        "messages_per_slot": msg_table,
        "rtts_50_slots_5_nodes": {
            "basic_paxos": c_b.total_rtts,
            "multi_paxos_steady": c_m.total_rtts,
            "multi_paxos_with_failover": c_f.total_rtts,
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
