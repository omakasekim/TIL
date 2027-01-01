#!/usr/bin/env python3
"""Network Routing: Distance-Vector (Count-to-Infinity vs. Poison Reverse) & BGP Path-Vector.

Implements:
1. Bellman-Ford Distance-Vector routing simulator on a multi-hop link-failure topology,
   quantifying convergence rounds for Naive DV vs. Split-Horizon with Poison Reverse.
2. BGP-4 Path-Vector protocol with AS-PATH loop prevention and Gao-Rexford business-policy
   ranking (Customer > Peer > Provider local preference, then shortest AS-PATH, then lowest ASN).
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

INF = 16  # RIP-style infinity metric


def simulate_dv_failure(poison_reverse: bool, max_rounds: int = 30) -> Tuple[int, List[int]]:
    """Simulate link failure B--C on topology A--B--C, tracking A's advertised distance to C."""
    # Initially converged: C->C=0, B->C=1 (via C), A->C=2 (via B)
    # Link B--C fails (cost becomes INF)
    adj = {"A": {"B": 1}, "B": {"A": 1, "C": INF}, "C": {"B": INF}}
    dist: Dict[str, int] = {"A": 2, "B": 1, "C": 0}
    nxt: Dict[str, Optional[str]] = {"A": "B", "B": "C", "C": None}
    trace_a: List[int] = [dist["A"]]

    for rnd in range(1, max_rounds + 1):
        # Collect advertisements from each neighbor
        new_dist = dict(dist)
        new_nxt = dict(nxt)
        changed = False
        for node in ("A", "B"):
            best_d = INF
            best_h: Optional[str] = None
            for nbr, link_cost in adj[node].items():
                if link_cost >= INF:
                    continue
                # What does `nbr` advertise to `node` for destination C?
                adv = dist[nbr]
                if poison_reverse and nxt[nbr] == node:
                    adv = INF
                cand = min(INF, link_cost + adv)
                if cand < best_d:
                    best_d = cand
                    best_h = nbr
            if best_d != dist[node] or best_h != nxt[node]:
                changed = True
            new_dist[node] = best_d
            new_nxt[node] = best_h
        dist, nxt = new_dist, new_nxt
        trace_a.append(dist["A"])
        if not changed and dist["A"] == INF and dist["B"] == INF:
            return rnd, trace_a
    return max_rounds, trace_a


@dataclass(frozen=True)
class BgpRoute:
    prefix: str
    as_path: Tuple[int, ...]
    local_pref: int  # 200=customer, 150=peer, 100=provider
    next_hop: int

    def rank_key(self) -> Tuple[int, int, int]:
        # Higher local_pref wins -> negate; shorter path wins; lower next_hop ASN breaks ties
        return (-self.local_pref, len(self.as_path), self.next_hop)


class BgpNetwork:
    """AS-level BGP path-vector simulator with loop prevention and Gao-Rexford local-pref."""

    def __init__(self) -> None:
        # edges[u][v] = relation of v from u's perspective ("customer", "peer", "provider")
        self.edges: Dict[int, Dict[int, str]] = {}
        self.rib: Dict[int, Dict[str, BgpRoute]] = {}
        self.origins: Dict[int, Dict[str, BgpRoute]] = {}
        self.loops_dropped = 0

    def add_link(self, u: int, v: int, rel_u_to_v: str) -> None:
        inv = {"customer": "provider", "provider": "customer", "peer": "peer"}[rel_u_to_v]
        self.edges.setdefault(u, {})[v] = rel_u_to_v
        self.edges.setdefault(v, {})[u] = inv
        self.rib.setdefault(u, {})
        self.rib.setdefault(v, {})

    def originate(self, asn: int, prefix: str) -> None:
        route = BgpRoute(prefix=prefix, as_path=(asn,), local_pref=300, next_hop=asn)
        self.origins.setdefault(asn, {})[prefix] = route
        self.rib.setdefault(asn, {})[prefix] = route

    def converge(self, max_rounds: int = 20) -> int:
        """Exchange routes until no AS changes its choice.

        Every round each AS chooses again from its own routes and what its neighbors
        advertise now, so a route that a neighbor has replaced is dropped.
        """
        pref_map = {"customer": 200, "peer": 150, "provider": 100}
        for rnd in range(1, max_rounds + 1):
            updates: List[Tuple[int, BgpRoute]] = []
            for u, routes in self.rib.items():
                for prefix, route in routes.items():
                    for v, rel_u_to_v in self.edges.get(u, {}).items():
                        # Loop check
                        if v in route.as_path:
                            self.loops_dropped += 1
                            continue
                        # Valley-free export: only export customer/originated routes to peers/providers
                        if route.local_pref < 200 and rel_u_to_v in ("peer", "provider"):
                            continue
                        rel_v_to_u = self.edges[v][u]
                        cand = BgpRoute(
                            prefix=prefix,
                            as_path=(v,) + route.as_path,
                            local_pref=pref_map[rel_v_to_u],
                            next_hop=u,
                        )
                        updates.append((v, cand))
            new_rib = {asn: dict(self.origins.get(asn, {})) for asn in self.rib}
            for v, cand in updates:
                cur = new_rib[v].get(cand.prefix)
                if cur is None or cand.rank_key() < cur.rank_key():
                    new_rib[v][cand.prefix] = cand
            changed = new_rib != self.rib
            self.rib = new_rib
            if not changed:
                return rnd
        return max_rounds


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    naive_rounds, naive_trace = simulate_dv_failure(poison_reverse=False, max_rounds=20)
    pr_rounds, pr_trace = simulate_dv_failure(poison_reverse=True, max_rounds=20)

    # Pad shorter trace to length 16 for clean line chart comparison
    horizon = 16
    n_pad = (naive_trace + [INF] * horizon)[:horizon]
    p_pad = (pr_trace + [INF] * horizon)[:horizon]

    line_chart(
        title="Distance-Vector Link Failure: Count-to-Infinity vs. Poison Reverse",
        subtitle="Router A's estimated distance to unreachable C (INF=16) after B--C fails",
        x_labels=[f"R{i}" for i in range(horizon)],
        series=[
            ("Naive DV (Count-to-Infinity)", [float(x) for x in n_pad]),
            ("Split-Horizon + Poison Reverse", [float(x) for x in p_pad]),
        ],
        y_label="Distance Metric (INF = 16)",
        out_path=out_dir / "dv_count_to_infinity.svg",
    )

    # BGP 6-AS Internet topology with Tier-1, Tier-2, and Customer ASes
    bgp = BgpNetwork()
    bgp.add_link(1, 2, "peer")
    bgp.add_link(1, 3, "customer")
    bgp.add_link(2, 4, "customer")
    bgp.add_link(3, 4, "peer")
    bgp.add_link(3, 5, "customer")
    bgp.add_link(4, 5, "customer")
    bgp.add_link(5, 6, "customer")
    bgp.originate(6, "203.0.113.0/24")
    bgp_rounds = bgp.converge()

    bar_chart(
        title="Routing Convergence Rounds: Naive DV vs. Poison Reverse vs. BGP-4",
        subtitle=f"Poison Reverse cuts DV failure convergence by {naive_rounds / pr_rounds:.1f}x; BGP converges via AS-PATH loop check",
        labels=["Naive DV (Failure)", "Poison Reverse DV", "BGP-4 (6-AS Topo)"],
        values=[float(naive_rounds), float(pr_rounds), float(bgp_rounds)],
        y_label="Rounds to Converge",
        out_path=out_dir / "routing_convergence_rounds.svg",
        colors=["#f43f5e", "#34d399", "#38bdf8"],
    )

    bgp_paths = {f"AS{asn}": list(r["203.0.113.0/24"].as_path) for asn, r in sorted(bgp.rib.items()) if "203.0.113.0/24" in r}
    return {
        "dv_naive_rounds": naive_rounds,
        "dv_poison_reverse_rounds": pr_rounds,
        "bgp_convergence_rounds": bgp_rounds,
        "bgp_loops_prevented": bgp.loops_dropped,
        "bgp_paths": bgp_paths,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
