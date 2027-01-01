#!/usr/bin/env python3
"""Master's Year 2: Databases — Adaptive Radix Tree (ART) vs. Fixed-256 Trie.

Implements:
1. Genuine Adaptive Radix Tree (ART, Leis et al.) with:
   - 4 dynamically resized internal node classes: Node4, Node16, Node48, Node256
     (exact byte-footprint accounting matching C/C++ struct layouts).
   - Path compression (pessimistic prefix collapsing) storing shared key
     prefixes directly inside internal nodes.
2. Fixed-256-Fanout Radix Trie (`FixedTrie256`) baseline.
   Both trees need prefix-free keys (fixed length, or ending in a terminator byte) and
   refuse a key that is a prefix of a stored key, or the other way round.
3. Benchmarks memory footprint (bytes/key) and lookup depth across Dense
   Sequential, Sparse Random 64-bit, and Shared-Prefix URL-like workloads.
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

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass
class ARTLeaf:
    key: bytes
    value: int


@dataclass
class ARTNode:
    prefix: bytes = b""
    kind: str = "Node4"  # Node4, Node16, Node48, Node256
    children: Dict[int, "ARTNode | ARTLeaf"] = field(default_factory=dict)

    def _update_kind(self) -> None:
        n = len(self.children)
        if n <= 4:
            self.kind = "Node4"
        elif n <= 16:
            self.kind = "Node16"
        elif n <= 48:
            self.kind = "Node48"
        else:
            self.kind = "Node256"

    def set_child(self, byte_val: int, child: "ARTNode | ARTLeaf") -> None:
        self.children[byte_val] = child
        self._update_kind()

    def byte_footprint(self) -> int:
        # Realistic C++ struct sizes (header + keys/index + 8B child pointers)
        base = 16 + len(self.prefix)
        if self.kind == "Node4":
            return base + 4 * 1 + 4 * 8       # 52 B
        if self.kind == "Node16":
            return base + 16 * 1 + 16 * 8     # 160 B
        if self.kind == "Node48":
            return base + 256 * 1 + 48 * 8    # 656 B
        return base + 256 * 8                 # 2064 B (Node256)


def _prefix_error(key: bytes) -> ValueError:
    return ValueError(f"key {key!r} is a prefix of a stored key, or a stored key is a prefix of it")


def _lcp_len(a: bytes, b: bytes, start_a: int = 0, start_b: int = 0) -> int:
    limit = min(len(a) - start_a, len(b) - start_b)
    i = 0
    while i < limit and a[start_a + i] == b[start_b + i]:
        i += 1
    return i


class AdaptiveRadixTree:
    """Adaptive Radix Tree with Node4/16/48/256 and path compression."""

    def __init__(self) -> None:
        self.root: Optional[ARTNode | ARTLeaf] = None

    def insert(self, key: bytes, value: int) -> None:
        if self.root is None:
            self.root = ARTLeaf(key, value)
            return
        self.root = self._insert(self.root, key, value, 0)

    def _insert(self, node: ARTNode | ARTLeaf, key: bytes, value: int, depth: int) -> ARTNode | ARTLeaf:
        if isinstance(node, ARTLeaf):
            if node.key == key:
                node.value = value
                return node
            # Split leaf into a new compressed Node4
            lcp = _lcp_len(node.key, key, depth, depth)
            new_depth = depth + lcp
            if new_depth >= min(len(node.key), len(key)):
                raise _prefix_error(key)
            internal = ARTNode(prefix=key[depth : depth + lcp])
            internal.set_child(node.key[new_depth], node)
            internal.set_child(key[new_depth], ARTLeaf(key, value))
            return internal

        # Internal node: check prefix match
        lcp = _lcp_len(node.prefix, key, 0, depth)
        if depth + lcp >= len(key):
            raise _prefix_error(key)
        if lcp < len(node.prefix):
            # Split compressed prefix
            split = ARTNode(prefix=node.prefix[:lcp])
            old_byte = node.prefix[lcp]
            node.prefix = node.prefix[lcp + 1 :]
            split.set_child(old_byte, node)
            split.set_child(key[depth + lcp], ARTLeaf(key, value))
            return split

        depth += len(node.prefix)
        byte_val = key[depth]
        if byte_val not in node.children:
            node.set_child(byte_val, ARTLeaf(key, value))
        else:
            node.set_child(byte_val, self._insert(node.children[byte_val], key, value, depth + 1))
        return node

    def lookup(self, key: bytes) -> Tuple[Optional[int], int]:
        """Return (value_or_None, nodes_visited)."""
        node = self.root
        depth = 0
        hops = 0
        while node is not None:
            hops += 1
            if isinstance(node, ARTLeaf):
                return (node.value if node.key == key else None), hops
            plen = len(node.prefix)
            if key[depth : depth + plen] != node.prefix:
                return None, hops
            depth += plen
            if depth >= len(key):
                return None, hops
            node = node.children.get(key[depth])
            depth += 1
        return None, hops

    def stats(self) -> Dict[str, int]:
        counts = {"Node4": 0, "Node16": 0, "Node48": 0, "Node256": 0, "Leaves": 0}
        total_bytes = 0
        stack: List[ARTNode | ARTLeaf] = []
        if self.root is not None:
            stack.append(self.root)
        while stack:
            cur = stack.pop()
            if isinstance(cur, ARTLeaf):
                counts["Leaves"] += 1
                total_bytes += 24 + len(cur.key)
            else:
                counts[cur.kind] += 1
                total_bytes += cur.byte_footprint()
                stack.extend(cur.children.values())
        counts["total_bytes"] = total_bytes
        return counts


class FixedTrie256:
    """Baseline uncompressed 256-way radix trie (each internal node = 2064 B)."""

    def __init__(self) -> None:
        self.root: Dict[int, object] = {}
        self.internal_nodes = 1
        self.leaf_count = 0

    def insert(self, key: bytes, value: int) -> None:
        cur = self.root
        for b in key[:-1]:
            nxt = cur.get(b)
            if nxt is None:
                nxt = {}
                cur[b] = nxt
                self.internal_nodes += 1
            if not isinstance(nxt, dict):
                raise _prefix_error(key)
            cur = nxt
        if isinstance(cur.get(key[-1]), dict):
            raise _prefix_error(key)
        if key[-1] not in cur:
            self.leaf_count += 1
        cur[key[-1]] = value

    def memory_bytes(self) -> int:
        return self.internal_nodes * 2064 + self.leaf_count * 24


def generate_workloads(n: int = 2000, seed: int = 42) -> Dict[str, List[bytes]]:
    rng = random.Random(seed)
    dense = [i.to_bytes(8, "big") for i in range(n)]
    sparse = [rng.getrandbits(64).to_bytes(8, "big") for _ in range(n)]
    urls = [
        f"https://api.example.com/v2/region-{i % 8}/service-{i % 16}/item-{i:06d}\x00".encode("ascii")
        for i in range(n)
    ]
    return {"Dense Seq": dense, "Sparse 64-bit": sparse, "URL Prefixes": urls}


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    workloads = generate_workloads(n=2000, seed=42)
    cats = list(workloads.keys())
    art_bpk: List[float] = []
    trie_bpk: List[float] = []
    summary: Dict[str, Dict[str, float]] = {}
    sparse_node_counts: Dict[str, int] = {}

    for name, keys in workloads.items():
        art = AdaptiveRadixTree()
        trie = FixedTrie256()
        for idx, k in enumerate(keys):
            art.insert(k, idx)
            trie.insert(k, idx)

        st = art.stats()
        total_hops = 0
        for idx in range(0, len(keys), 4):
            val, hops = art.lookup(keys[idx])
            assert val == idx
            total_hops += hops

        a_bpk = round(st["total_bytes"] / len(keys), 1)
        t_bpk = round(trie.memory_bytes() / len(keys), 1)
        art_bpk.append(a_bpk)
        trie_bpk.append(t_bpk)
        summary[name] = {
            "art_bytes_per_key": a_bpk,
            "trie256_bytes_per_key": t_bpk,
            "compression_x": round(t_bpk / a_bpk, 2),
            "avg_lookup_hops": round(total_hops / (len(keys) // 4), 2),
        }
        if name == "Sparse 64-bit":
            sparse_node_counts = {k: st[k] for k in ("Node4", "Node16", "Node48", "Node256")}

    grouped_bar_chart(
        title="Memory Footprint per Key: Adaptive Radix Tree (ART) vs. Fixed-256 Trie",
        subtitle="2,000 keys/workload: adaptive node sizing + path compression saves memory on sparse and shared-prefix keys",
        categories=cats,
        series=[("Fixed-256 Trie (B/key)", trie_bpk), ("ART (B/key)", art_bpk)],
        y_label="Bytes per Key",
        out_path=out_dir / "art_vs_trie_memory.svg",
    )

    bar_chart(
        title="ART Adaptive Node Type Distribution (2,000 Sparse 64-bit Keys)",
        subtitle="Most internal nodes stay compact Node4/Node16 rather than allocating 2 KiB Node256 arrays",
        labels=list(sparse_node_counts.keys()),
        values=[float(v) for v in sparse_node_counts.values()],
        y_label="Node Count",
        out_path=out_dir / "art_node_distribution.svg",
        colors=["#34d399", "#38bdf8", "#f59e0b", "#f43f5e"],
    )

    return {"workloads": summary, "sparse_node_counts": sparse_node_counts}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
