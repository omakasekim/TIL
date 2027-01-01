#!/usr/bin/env python3
"""Master's Year 2: Distributed Systems — SWIM Gossip & Failure Detection.

Implements:
1. SWIM (Scalable Weakly-consistent Infection-style Process Group Membership):
   - Constant O(1) per-node probe load per protocol period (1 direct ping +
     k indirect ping-req probes on timeout).
   - Suspicion mechanism reducing false positives under transient packet loss:
     a failed probe only marks a peer as suspected, the suspicion is gossiped, and
     a live peer that hears of it refutes it with a higher incarnation number.
   - Piggybacked epidemic gossip dissemination spreading membership updates
     across N nodes in O(log N) protocol periods.
2. Comparison against All-to-All Heartbeat failure detection (O(N) messages
   per node per period, O(N^2) cluster-wide).
"""

from __future__ import annotations

import json
import math
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class SWIMNode:
    node_id: int
    alive: bool = True
    known_dead: Set[int] = field(default_factory=set)
    suspected: Dict[int, Tuple[int, int]] = field(default_factory=dict)  # target -> (incarnation, since period)
    incarnations: Dict[int, int] = field(default_factory=dict)  # highest "alive" incarnation heard, per node


def _probe(
    rng: random.Random,
    prober_id: int,
    target: SWIMNode,
    alive_ids: List[int],
    k_indirect: int,
    packet_loss: float,
) -> Tuple[bool, bool, int]:
    """One SWIM probe: direct ping, then ping-req through helpers. Returns (direct_ok, indirect_ok, messages)."""
    # Direct Ping (2 msgs: ping + ack)
    messages = 2
    if target.alive and rng.random() >= packet_loss:
        return True, False, messages

    # Indirect Ping-Req through k random peers (4*k msgs worst case)
    candidates = [i for i in alive_ids if i != prober_id and i != target.node_id]
    for _ in rng.sample(candidates, min(k_indirect, len(candidates))):
        messages += 4
        # Two hops (helper->target->helper) succeed if target alive & neither hop drops
        if target.alive and rng.random() >= packet_loss and rng.random() >= packet_loss:
            return False, True, messages
    return False, False, messages


def simulate_swim_gossip(
    num_nodes: int,
    k_indirect: int = 3,
    packet_loss: float = 0.05,
    seed: int = 42,
) -> Dict[str, float]:
    """Simulate SWIM failure detection and epidemic dissemination after node 0 crashes."""
    rng = random.Random(seed)
    nodes = [SWIMNode(i) for i in range(num_nodes)]
    # Crash node 0 at round 0
    nodes[0].alive = False
    alive_ids = list(range(1, num_nodes))

    total_messages = 0
    false_positives_direct_only = 0
    false_positives_with_indirect = 0
    detection_round = -1
    full_dissemination_round = -1

    for rnd in range(1, 60):
        # Each alive node runs 1 SWIM protocol period: probe 1 random peer
        new_infections: Set[int] = set()
        for node in nodes:
            if not node.alive:
                continue
            target_id = rng.randrange(num_nodes)
            while target_id == node.node_id:
                target_id = rng.randrange(num_nodes)
            target = nodes[target_id]

            direct_ok, indirect_ok, messages = _probe(rng, node.node_id, target, alive_ids, k_indirect, packet_loss)
            total_messages += messages

            if not direct_ok:
                if target.alive:
                    false_positives_direct_only += 1
                if not indirect_ok:
                    if target.alive:
                        false_positives_with_indirect += 1
                    else:
                        if detection_round == -1:
                            detection_round = rnd
                        node.known_dead.add(target_id)

            # Piggyback gossip: if either side knows node 0 is dead, infect the other.
            # It rides on the probe's own packets, so a probe that got no answer carries none.
            if direct_ok or indirect_ok:
                if 0 in node.known_dead and 0 not in target.known_dead:
                    new_infections.add(target_id)
                elif 0 in target.known_dead and 0 not in node.known_dead:
                    new_infections.add(node.node_id)

        for nid in new_infections:
            nodes[nid].known_dead.add(0)

        infected = sum(1 for n in nodes if n.alive and 0 in n.known_dead)
        if infected == len(alive_ids) and full_dissemination_round == -1:
            full_dissemination_round = rnd
            break

    rounds_run = full_dissemination_round if full_dissemination_round != -1 else 60
    swim_msgs_per_node_per_round = total_messages / max(len(alive_ids) * rounds_run, 1)
    all_to_all_msgs_per_node_per_round = float(num_nodes - 1) * 2.0

    return {
        "num_nodes": float(num_nodes),
        "swim_msgs_per_node": round(swim_msgs_per_node_per_round, 2),
        "all_to_all_msgs_per_node": round(all_to_all_msgs_per_node_per_round, 2),
        "detection_round": float(detection_round),
        "dissemination_rounds": float(max(0, rounds_run - max(detection_round, 0))),
        "theoretical_log2_n": round(math.log2(num_nodes), 2),
        "fp_direct_only": float(false_positives_direct_only),
        "fp_with_indirect": float(false_positives_with_indirect),
    }


def _gossip(src: SWIMNode, dst: SWIMNode, period: int) -> None:
    """Piggyback the membership news of `src` onto a packet that reaches `dst`."""
    for target, (incarnation, _) in src.suspected.items():
        if target == dst.node_id:
            # dst hears that it is suspected and refutes with a higher incarnation number
            dst.incarnations[target] = max(dst.incarnations.get(target, 0), incarnation + 1)
        elif target not in dst.suspected and incarnation >= dst.incarnations.get(target, 0):
            dst.suspected[target] = (incarnation, period)
    for target, incarnation in src.incarnations.items():
        if incarnation > dst.incarnations.get(target, 0):
            dst.incarnations[target] = incarnation
    dst.known_dead |= src.known_dead
    for target in [t for t, (inc, _) in dst.suspected.items() if inc < dst.incarnations.get(t, 0) or t in dst.known_dead]:
        del dst.suspected[target]


def simulate_suspicion(
    num_nodes: int,
    suspicion_periods: int,
    k_indirect: int = 1,
    packet_loss: float = 0.20,
    periods: int = 60,
    seed: int = 42,
) -> Dict[str, float]:
    """Run SWIM with a suspicion timeout on a lossy network after node 0 crashes.

    `suspicion_periods = 0` declares a peer dead on its first failed probe. Otherwise the
    peer stays suspected for that many periods and is declared dead only if no refutation
    arrives in time.
    """
    rng = random.Random(seed)
    nodes = [SWIMNode(i) for i in range(num_nodes)]
    nodes[0].alive = False
    alive_ids = list(range(1, num_nodes))
    wrongly_declared: Set[int] = set()
    crash_known_by_all = -1

    for period in range(1, periods + 1):
        for node_id in alive_ids:
            node = nodes[node_id]
            target = nodes[rng.choice([i for i in range(num_nodes) if i != node_id])]
            direct_ok, indirect_ok, _ = _probe(rng, node_id, target, alive_ids, k_indirect, packet_loss)
            if direct_ok or indirect_ok:
                _gossip(node, target, period)
                _gossip(target, node, period)
            elif target.node_id not in node.known_dead and target.node_id not in node.suspected:
                node.suspected[target.node_id] = (node.incarnations.get(target.node_id, 0), period)

        for node_id in alive_ids:
            node = nodes[node_id]
            for target_id in [t for t, (_, since) in node.suspected.items() if period - since >= suspicion_periods]:
                del node.suspected[target_id]
                node.known_dead.add(target_id)
                if nodes[target_id].alive:
                    wrongly_declared.add(target_id)

        if crash_known_by_all == -1 and all(0 in nodes[i].known_dead for i in alive_ids):
            crash_known_by_all = period

    return {
        "suspicion_periods": float(suspicion_periods),
        "live_nodes_declared_dead": float(len(wrongly_declared)),
        "crash_known_by_all_period": float(crash_known_by_all),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    sizes = [16, 32, 64, 128, 256]
    results = [simulate_swim_gossip(n, k_indirect=3, packet_loss=0.05, seed=42 + n) for n in sizes]

    line_chart(
        title="Per-Node Failure-Detection Message Load: SWIM O(1) vs. All-to-All O(N)",
        subtitle="Messages sent/received per node per protocol period across cluster sizes N=16..256",
        x_labels=[f"N={n}" for n in sizes],
        series=[
            ("All-to-All Heartbeat (msgs/node)", [r["all_to_all_msgs_per_node"] for r in results]),
            ("SWIM Direct + k=3 Indirect (msgs/node)", [r["swim_msgs_per_node"] for r in results]),
        ],
        y_label="Messages / Node / Period",
        out_path=out_dir / "swim_message_scalability.svg",
    )

    grouped_bar_chart(
        title="SWIM Epidemic Gossip Dissemination Rounds vs. log2(N)",
        subtitle="Rounds to infect 100% of alive cluster members after crash detection (piggybacked updates)",
        categories=[f"N={n}" for n in sizes],
        series=[
            ("Measured Dissemination Rounds", [r["dissemination_rounds"] for r in results]),
            ("log2(N) Reference", [r["theoretical_log2_n"] for r in results]),
        ],
        y_label="Protocol Periods",
        out_path=out_dir / "swim_dissemination_rounds.svg",
    )

    suspicion = [simulate_suspicion(64, s) for s in (0, 4, 8, 12)]
    return {"cluster_scaling": results, "suspicion_n64_loss20": suspicion}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
