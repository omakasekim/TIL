#!/usr/bin/env python3
"""Master's Year 2: ML Systems — KV-Cache PagedAttention & Copy-on-Write Prefix Sharing.

Implements:
1. vLLM-style PagedAttention Block Allocator (`PagedKVManager`):
   - Partitions physical GPU HBM into fixed-size KV blocks (e.g., 16 tokens/block).
   - Maps each sequence's logical blocks to non-contiguous physical frames via a
     per-sequence Block Table (zero external fragmentation, < 1 block internal waste).
   - Reference-counted Copy-on-Write (CoW) prefix sharing for parallel sampling
     / beam search sharing a common prompt.
2. Compares against Contiguous Pre-Allocated KV-Cache (reserving max_seq_len per
   request) on HBM utilization waste (%) and maximum concurrent batch capacity.
"""

from __future__ import annotations

import json
import math
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class SequenceState:
    seq_id: int
    num_tokens: int
    block_table: List[int] = field(default_factory=list)


class PagedKVManager:
    """Physical KV-block allocator with reference-counted CoW prefix sharing."""

    def __init__(self, total_token_slots: int, block_size: int = 16) -> None:
        self.block_size = block_size
        self.num_blocks = total_token_slots // block_size
        self.free_blocks: List[int] = list(range(self.num_blocks))
        self.ref_counts: Dict[int, int] = {}
        self.sequences: Dict[int, SequenceState] = {}

    def _alloc_block(self) -> int:
        if not self.free_blocks:
            raise MemoryError("KV-cache OOM")
        blk = self.free_blocks.pop()
        self.ref_counts[blk] = 1
        return blk

    def _release_block(self, blk: int) -> None:
        self.ref_counts[blk] -= 1
        if self.ref_counts[blk] == 0:
            del self.ref_counts[blk]
            self.free_blocks.append(blk)

    def _check_new(self, seq_id: int) -> None:
        if seq_id in self.sequences:
            raise ValueError(f"Sequence {seq_id} already exists")

    def allocate_sequence(self, seq_id: int, num_tokens: int) -> bool:
        self._check_new(seq_id)
        needed = math.ceil(num_tokens / self.block_size)
        if needed > len(self.free_blocks):
            return False
        blks = [self._alloc_block() for _ in range(needed)]
        self.sequences[seq_id] = SequenceState(seq_id, num_tokens, blks)
        return True

    def append_tokens(self, seq_id: int, num_tokens: int) -> bool:
        """Write `num_tokens` more tokens. A shared, partly filled tail block is copied first."""
        if num_tokens == 0:
            return True
        seq = self.sequences[seq_id]
        tail_is_partial = seq.num_tokens % self.block_size != 0
        copy_tail = tail_is_partial and self.ref_counts[seq.block_table[-1]] > 1
        new_total = math.ceil((seq.num_tokens + num_tokens) / self.block_size)
        grow = new_total - len(seq.block_table)
        if grow + copy_tail > len(self.free_blocks):
            return False
        if copy_tail:
            self._release_block(seq.block_table[-1])
            seq.block_table[-1] = self._alloc_block()
        seq.block_table.extend(self._alloc_block() for _ in range(grow))
        seq.num_tokens += num_tokens
        return True

    def fork_sequence_cow(self, parent_id: int, child_id: int, extra_tokens: int) -> bool:
        """Fork a sequence that shares all of its parent's blocks, then write `extra_tokens` to it."""
        self._check_new(child_id)
        parent = self.sequences[parent_id]
        for b in parent.block_table:
            self.ref_counts[b] += 1
        self.sequences[child_id] = SequenceState(child_id, parent.num_tokens, list(parent.block_table))
        if not self.append_tokens(child_id, extra_tokens):
            self.free_sequence(child_id)
            return False
        return True

    def free_sequence(self, seq_id: int) -> None:
        """Drop a sequence. Its blocks go back to the pool once no other sequence uses them."""
        for b in self.sequences.pop(seq_id).block_table:
            self._release_block(b)

    def allocated_token_slots(self) -> int:
        return (self.num_blocks - len(self.free_blocks)) * self.block_size

    def used_logical_tokens(self) -> int:
        return sum(s.num_tokens for s in self.sequences.values())


def run_fragmentation_benchmark(max_seq_len: int = 2048, total_slots: int = 32768, seed: int = 42) -> Dict[str, object]:
    """Compare Contiguous vs. PagedAttention across request length distributions."""
    rng = random.Random(seed)
    # Realistic LLM output lengths: short chat turns (64..600) inside 2048 context window
    req_lengths = [rng.randint(64, 600) for _ in range(200)]

    # 1. Contiguous pre-allocation: every active sequence reserves max_seq_len slots
    contig_capacity = total_slots // max_seq_len
    contig_used = sum(req_lengths[:contig_capacity])
    contig_waste_pct = round((1.0 - contig_used / (contig_capacity * max_seq_len)) * 100.0, 2)

    # 2. PagedAttention (block_size = 16)
    paged = PagedKVManager(total_token_slots=total_slots, block_size=16)
    paged_admitted = 0
    for idx, length in enumerate(req_lengths):
        if paged.allocate_sequence(idx, length):
            paged_admitted += 1
        else:
            break
    paged_alloc = paged.allocated_token_slots()
    paged_used = paged.used_logical_tokens()
    paged_waste_pct = round((1.0 - paged_used / max(paged_alloc, 1)) * 100.0, 2)

    # 3. Copy-on-Write prefix sharing across parallel sample widths n in {1, 2, 4, 8}
    prompt_len = 512
    gen_len = 128
    beam_widths = [1, 2, 4, 8]
    cow_slots: List[float] = []
    nocow_slots: List[float] = []
    cow_table: Dict[str, Dict[str, float]] = {}

    for bw in beam_widths:
        # Without CoW: each sample duplicates prompt_len + gen_len
        no_cow_mgr = PagedKVManager(total_token_slots=65536, block_size=16)
        for s in range(bw):
            no_cow_mgr.allocate_sequence(s, prompt_len + gen_len)
        # With CoW: prompt blocks shared across all bw completions
        cow_mgr = PagedKVManager(total_token_slots=65536, block_size=16)
        cow_mgr.allocate_sequence(0, prompt_len)
        for s in range(1, bw + 1):
            cow_mgr.fork_sequence_cow(0, s, gen_len)
        n_s = float(no_cow_mgr.allocated_token_slots())
        c_s = float(cow_mgr.allocated_token_slots())
        nocow_slots.append(n_s)
        cow_slots.append(c_s)
        cow_table[f"n={bw}"] = {
            "no_cow_slots": n_s,
            "cow_slots": c_s,
            "savings_pct": round((1.0 - c_s / n_s) * 100.0, 2),
        }

    return {
        "contiguous_max_batch": contig_capacity,
        "contiguous_waste_pct": contig_waste_pct,
        "paged_max_batch": paged_admitted,
        "paged_waste_pct": paged_waste_pct,
        "batch_speedup_x": round(paged_admitted / max(contig_capacity, 1), 2),
        "cow_prefix_sharing": cow_table,
        "_chart_beams": (beam_widths, nocow_slots, cow_slots),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    res = run_fragmentation_benchmark()
    beam_widths, nocow_slots, cow_slots = res.pop("_chart_beams")  # type: ignore[misc]

    grouped_bar_chart(
        title="KV-Cache Memory Waste & Max Batch Capacity: Contiguous vs. PagedAttention",
        subtitle="32,768-token HBM budget (max_seq=2048, block=16): PagedAttention cuts waste from 88% to about 2%",
        categories=["Memory Waste (%)", "Max Concurrent Batch"],
        series=[
            ("Contiguous Pre-Alloc", [float(res["contiguous_waste_pct"]), float(res["contiguous_max_batch"])]),
            ("PagedAttention (B=16)", [float(res["paged_waste_pct"]), float(res["paged_max_batch"])]),
        ],
        y_label="Percent / Sequences",
        out_path=out_dir / "paged_attention_waste.svg",
    )

    line_chart(
        title="Copy-on-Write (CoW) Prefix Sharing KV-Cache Footprint (512-tok Prompt + 128-tok Gen)",
        subtitle="Sharing physical prompt blocks across parallel samples (n=1..8) saves up to 70% HBM",
        x_labels=[f"n={b}" for b in beam_widths],
        series=[
            ("No Sharing (Token Slots)", nocow_slots),
            ("PagedAttention CoW (Token Slots)", cow_slots),
        ],
        y_label="Physical KV Token Slots",
        out_path=out_dir / "paged_attention_batch_capacity.svg",
    )

    return res


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
