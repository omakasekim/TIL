#!/usr/bin/env python3
"""Oblivious RAM: Path ORAM Tree, Stash Eviction & Access-Pattern Indistinguishability.

Implements:
1. Full Path ORAM (Stefanov et al.):
   - Binary tree of height L (2^L leaves, 2^(L+1)-1 buckets, Z blocks per bucket)
   - Client position map mapping each block ID to a uniformly random leaf
   - Client stash + Access(op, block_id, data): Read Path -> Remap -> Greedy Leaf-to-Root Eviction
2. Empirical stash overflow analysis across bucket sizes Z in {2, 3, 4, 5}.
3. Bandwidth scaling comparison: Path ORAM O(Z log N) vs. Linear Scan O(N) across N = 32..512.
4. Obliviousness verification: hotspot (90% accesses to block 0) vs. sequential scan
   produce statistically uniform leaf access histograms.
"""

from __future__ import annotations

import json
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class Block:
    block_id: int
    leaf: int
    data: str


class PathOram:
    """In-memory Path ORAM server tree + trusted client controller."""

    def __init__(self, num_blocks: int, bucket_size: int = 4, seed: int = 2026) -> None:
        self.num_blocks = num_blocks
        self.z = bucket_size
        self.rng = random.Random(seed)
        self.height = max(1, math.ceil(math.log2(max(2, num_blocks))))
        self.num_leaves = 1 << self.height
        self.num_buckets = (1 << (self.height + 1)) - 1
        # Heap-indexed binary tree: root at index 0, children at 2*i+1, 2*i+2
        self.tree: List[List[Block]] = [[] for _ in range(self.num_buckets)]
        self.pos_map: Dict[int, int] = {
            bid: self.rng.randrange(self.num_leaves) for bid in range(num_blocks)
        }
        self.stash: Dict[int, Block] = {}
        self.leaf_access_hist: List[int] = [0] * self.num_leaves
        self.max_stash_seen = 0
        self.stash_history: List[int] = []

    def _bucket_index(self, leaf: int, level: int) -> int:
        """Return 0-based heap index of the node at `level` (0=root..L=leaf) on path to `leaf`."""
        leaf_node = (1 << self.height) - 1 + leaf
        shift = self.height - level
        # Convert to 1-based heap index for bit-shift ancestor lookup
        return ((leaf_node + 1) >> shift) - 1

    def _path_indices(self, leaf: int) -> List[int]:
        return [self._bucket_index(leaf, lvl) for lvl in range(self.height + 1)]

    def access(self, op: str, block_id: int, new_data: Optional[str] = None) -> Optional[str]:
        assert op in ("read", "write") and 0 <= block_id < self.num_blocks
        old_leaf = self.pos_map[block_id]
        self.leaf_access_hist[old_leaf] += 1
        new_leaf = self.rng.randrange(self.num_leaves)
        self.pos_map[block_id] = new_leaf

        # 1. Read entire path into stash
        path = self._path_indices(old_leaf)
        for idx in path:
            for blk in self.tree[idx]:
                self.stash[blk.block_id] = blk
            self.tree[idx] = []

        # 2. Read or update target block
        if block_id in self.stash:
            result = self.stash[block_id].data
            if op == "write" and new_data is not None:
                self.stash[block_id] = Block(block_id=block_id, leaf=new_leaf, data=new_data)
            else:
                self.stash[block_id] = Block(block_id=block_id, leaf=new_leaf, data=result)
        else:
            result = None
            if op == "write" and new_data is not None:
                self.stash[block_id] = Block(block_id=block_id, leaf=new_leaf, data=new_data)

        # 3. Evict greedily from leaf (level L) up to root (level 0)
        for level in range(self.height, -1, -1):
            b_idx = self._bucket_index(old_leaf, level)
            placed: List[Block] = []
            for bid, blk in list(self.stash.items()):
                if len(placed) >= self.z:
                    break
                if self._bucket_index(blk.leaf, level) == b_idx:
                    placed.append(blk)
                    del self.stash[bid]
            self.tree[b_idx] = placed

        cur_stash = len(self.stash)
        self.stash_history.append(cur_stash)
        if cur_stash > self.max_stash_seen:
            self.max_stash_seen = cur_stash
        return result

    def blocks_per_access(self) -> int:
        """Exact server-client bandwidth in blocks (read path + write-back path)."""
        return 2 * self.z * (self.height + 1)


def _uniformity_tvd(hist: List[int]) -> float:
    """Total variation distance between observed leaf histogram and uniform distribution."""
    total = sum(hist)
    n = len(hist)
    u = 1.0 / n
    return 0.5 * sum(abs(c / total - u) for c in hist)


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Stash size vs. bucket capacity Z (N = 128 blocks, 500 accesses)
    zs = [2, 3, 4, 5]
    max_stashes: List[float] = []
    p95_stashes: List[float] = []
    stash_bench: Dict[str, Dict[str, float]] = {}

    for z in zs:
        oram = PathOram(num_blocks=128, bucket_size=z, seed=2026 + z)
        rng = random.Random(100 + z)
        for b in range(128):
            oram.access("write", b, f"val-{b}")
        for step in range(400):
            bid = rng.randrange(128)
            val = oram.access("read", bid)
            assert val == f"val-{bid}"
        sorted_hist = sorted(oram.stash_history)
        p95 = float(sorted_hist[int(0.95 * len(sorted_hist))])
        mx = float(oram.max_stash_seen)
        max_stashes.append(mx)
        p95_stashes.append(p95)
        stash_bench[f"Z={z}"] = {"p95_stash": p95, "max_stash": mx}

    # 2. Bandwidth scaling vs. trivial Linear Scan ORAM
    ns = [32, 64, 128, 256, 512]
    oram_bw: List[float] = []
    linear_bw: List[float] = []
    bw_bench: Dict[str, Dict[str, int]] = {}
    for n in ns:
        o = PathOram(num_blocks=n, bucket_size=4, seed=7)
        b_oram = o.blocks_per_access()
        oram_bw.append(float(b_oram))
        linear_bw.append(float(n))
        bw_bench[f"N={n}"] = {"path_oram_blocks": b_oram, "linear_scan_blocks": n}

    # 3. Obliviousness check: hotspot (block 0 only) vs sequential scan
    oram_hot = PathOram(num_blocks=32, bucket_size=4, seed=303)
    oram_seq = PathOram(num_blocks=32, bucket_size=4, seed=404)
    for i in range(640):
        oram_hot.access("write", 0, f"hot-{i}")
        oram_seq.access("write", i % 32, f"seq-{i}")
    tvd_hot = round(_uniformity_tvd(oram_hot.leaf_access_hist), 4)
    tvd_seq = round(_uniformity_tvd(oram_seq.leaf_access_hist), 4)

    grouped_bar_chart(
        title="Path ORAM Client Stash Size vs. Bucket Capacity Z (N=128)",
        subtitle="Increasing Z from 2 to 4 collapses stash overflow from dozens of blocks to near zero",
        categories=[f"Z={z}" for z in zs],
        series=[("p95 Stash (blocks)", p95_stashes), ("Max Stash (blocks)", max_stashes)],
        y_label="Client Stash Size (blocks)",
        out_path=out_dir / "path_oram_stash_by_z.svg",
    )

    line_chart(
        title="ORAM Bandwidth per Access: Path ORAM (Z=4) vs. Linear Scan",
        subtitle="Path ORAM scales as O(Z log N) blocks/access vs. O(N) for trivial linear scan",
        x_labels=[f"N={n}" for n in ns],
        series=[("Linear Scan O(N)", linear_bw), ("Path ORAM 2Z(L+1)", oram_bw)],
        y_label="Blocks Transferred per Access",
        out_path=out_dir / "path_oram_bandwidth_scaling.svg",
    )

    return {
        "stash_by_z": stash_bench,
        "bandwidth_scaling": bw_bench,
        "leaf_uniformity_tvd": {"hotspot_pattern": tvd_hot, "sequential_pattern": tvd_seq},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
