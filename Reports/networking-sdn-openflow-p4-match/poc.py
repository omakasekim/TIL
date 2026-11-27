#!/usr/bin/env python3
"""Masters-Y1 Module 13: SDN Data Plane — OpenFlow Match-Action & P4 Pipeline.

Implements and benchmarks three packet classification engines:
1. OpenFlow Linear TCAM Wildcard Table: priority-ordered sequential mask matching O(N).
2. Longest Prefix Match (LPM) Binary Radix Trie: O(W) = O(32) deterministic IPv4 routing.
3. Tuple Space Search (TSS): partitions wildcard rules by unique `(src_mask, dst_mask, proto_mask)`
   bitmask tuples into hash tables, matching in O(#tuples) hash probes.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass(frozen=True)
class Packet:
    src_ip: int
    dst_ip: int
    proto: int  # 6=TCP, 17=UDP, 1=ICMP
    dst_port: int


@dataclass(frozen=True)
class FlowRule:
    priority: int
    src_ip: int
    src_mask: int
    dst_ip: int
    dst_mask: int
    proto: int
    proto_mask: int
    action: str


# ---------------------------------------------------------------------------
# 1. OpenFlow Linear Wildcard Table
# ---------------------------------------------------------------------------

class LinearFlowTable:
    def __init__(self, rules: List[FlowRule]) -> None:
        self.rules = sorted(rules, key=lambda r: -r.priority)

    def lookup(self, pkt: Packet) -> Tuple[str, int]:
        ops = 0
        for r in self.rules:
            ops += 1
            if (
                (pkt.src_ip & r.src_mask) == (r.src_ip & r.src_mask)
                and (pkt.dst_ip & r.dst_mask) == (r.dst_ip & r.dst_mask)
                and (pkt.proto & r.proto_mask) == (r.proto & r.proto_mask)
            ):
                return r.action, ops
        return "DROP", ops


# ---------------------------------------------------------------------------
# 2. Tuple Space Search (OVS Megaflow / P4 Multi-Tuple Classifier)
# ---------------------------------------------------------------------------

class TupleSpaceTable:
    def __init__(self, rules: List[FlowRule]) -> None:
        self.tables: Dict[Tuple[int, int, int], Dict[Tuple[int, int, int], FlowRule]] = {}
        for r in sorted(rules, key=lambda x: -x.priority):
            mask_tuple = (r.src_mask, r.dst_mask, r.proto_mask)
            key = (r.src_ip & r.src_mask, r.dst_ip & r.dst_mask, r.proto & r.proto_mask)
            tbl = self.tables.setdefault(mask_tuple, {})
            if key not in tbl:
                tbl[key] = r

    def lookup(self, pkt: Packet) -> Tuple[str, int]:
        best: Optional[FlowRule] = None
        ops = 0
        for (sm, dm, pm), tbl in self.tables.items():
            ops += 1  # 1 hash probe per distinct mask tuple
            key = (pkt.src_ip & sm, pkt.dst_ip & dm, pkt.proto & pm)
            cand = tbl.get(key)
            if cand is not None and (best is None or cand.priority > best.priority):
                best = cand
        return (best.action if best is not None else "DROP"), ops


# ---------------------------------------------------------------------------
# 3. Binary Radix Trie for IPv4 Longest Prefix Match (LPM)
# ---------------------------------------------------------------------------

@dataclass
class TrieNode:
    children: List[Optional[TrieNode]] = field(default_factory=lambda: [None, None])
    action: Optional[str] = None


class LPMTrie:
    def __init__(self) -> None:
        self.root = TrieNode()

    def insert(self, ip: int, prefix_len: int, action: str) -> None:
        node = self.root
        for bit_idx in range(31, 31 - prefix_len, -1):
            bit = (ip >> bit_idx) & 1
            nxt = node.children[bit]
            if nxt is None:
                nxt = TrieNode()
                node.children[bit] = nxt
            node = nxt
        node.action = action

    def lookup(self, ip: int) -> Tuple[str, int]:
        node: Optional[TrieNode] = self.root
        best = "DROP"
        ops = 0
        for bit_idx in range(31, -1, -1):
            if node is None:
                break
            ops += 1
            if node.action is not None:
                best = node.action
            bit = (ip >> bit_idx) & 1
            node = node.children[bit]
        if node is not None and node.action is not None:
            best = node.action
        return best, ops


def prefix_to_mask(prefix_len: int) -> int:
    return (0xFFFFFFFF << (32 - prefix_len)) & 0xFFFFFFFF if prefix_len > 0 else 0


def generate_ruleset(num_rules: int, seed: int = 42) -> Tuple[List[FlowRule], LPMTrie]:
    rng = random.Random(seed)
    # Realistic SDN tables have ~6-10 distinct mask templates
    templates = [
        (32, 32, 0xFF),
        (24, 24, 0xFF),
        (24, 16, 0xFF),
        (16, 24, 0x00),
        (0, 24, 0xFF),
        (0, 16, 0x00),
    ]
    rules: List[FlowRule] = []
    trie = LPMTrie()
    for i in range(num_rules):
        sp, dp, pm = templates[i % len(templates)]
        sip = rng.getrandbits(32)
        dip = rng.getrandbits(32)
        proto = rng.choice([6, 17, 1])
        act = f"FWD_PORT_{(i % 8) + 1}"
        rules.append(FlowRule(
            priority=num_rules - i,
            src_ip=sip,
            src_mask=prefix_to_mask(sp),
            dst_ip=dip,
            dst_mask=prefix_to_mask(dp),
            proto=proto,
            proto_mask=pm,
            action=act,
        ))
        trie.insert(dip, max(8, dp), act)
    return rules, trie


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    table_sizes = [64, 256, 1024, 4096]
    lin_ops, tss_ops, lpm_ops = [], [], []
    table: Dict[str, Dict[str, float]] = {}

    for sz in table_sizes:
        rules, trie = generate_ruleset(sz, seed=42 + sz)
        lin = LinearFlowTable(rules)
        tss = TupleSpaceTable(rules)
        rng = random.Random(99)
        pkts = [
            Packet(rng.getrandbits(32), rng.getrandbits(32), rng.choice([6, 17, 1]), rng.randint(1, 65535))
            for _ in range(300)
        ]
        # Inject 50% matching packets from existing rules
        for idx in range(0, 150):
            r = rules[(idx * 7) % len(rules)]
            pkts[idx] = Packet(r.src_ip, r.dst_ip, r.proto, 443)

        l_tot, t_tot, p_tot = 0, 0, 0
        for pkt in pkts:
            a1, o1 = lin.lookup(pkt)
            a2, o2 = tss.lookup(pkt)
            _, o3 = trie.lookup(pkt.dst_ip)
            assert a1 == a2, f"Classifier mismatch: {a1} != {a2}"
            l_tot += o1
            t_tot += o2
            p_tot += o3

        n = len(pkts)
        lin_avg = round(l_tot / n, 2)
        tss_avg = round(t_tot / n, 2)
        lpm_avg = round(p_tot / n, 2)
        lin_ops.append(lin_avg)
        tss_ops.append(tss_avg)
        lpm_ops.append(lpm_avg)
        table[f"{sz}_rules"] = {
            "linear_tcam_ops": lin_avg,
            "lpm_trie_ops": lpm_avg,
            "tuple_space_ops": tss_avg,
        }

    line_chart(
        title="SDN Packet Classification Cost vs. Flow-Table Size",
        subtitle="Average lookup operations per packet: Linear Scan O(N) vs. LPM Trie O(W) vs. TSS O(#Tuples)",
        x_labels=[f"{s} Rules" for s in table_sizes],
        series=[
            ("Linear TCAM Scan", lin_ops),
            ("LPM Binary Trie", lpm_ops),
            ("Tuple Space Search", tss_ops),
        ],
        y_label="Avg Operations / Packet",
        out_path=out_dir / "sdn_lookup_ops.svg",
    )

    grouped_bar_chart(
        title="Constant-Time Classifiers at 4,096 Rules: LPM Trie vs. Tuple Space Search",
        subtitle="Eliminating linear rule scans keeps data-plane pipeline lookup cost bounded",
        categories=[f"{s} Rules" for s in table_sizes],
        series=[
            ("LPM Trie (ops/pkt)", lpm_ops),
            ("TSS Hash Probes (ops/pkt)", tss_ops),
        ],
        y_label="Operations / Packet",
        out_path=out_dir / "p4_constant_classifiers.svg",
    )

    return {"classifier_ops_per_packet": table}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
