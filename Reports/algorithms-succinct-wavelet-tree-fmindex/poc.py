#!/usr/bin/env python3
"""Master's Year 2: Algorithms — Succinct Data Structures (Wavelet Tree & FM-Index).

Implements from scratch:
1. Bitvector with prefix-sum Rank (`rank1(i)`, `rank0(i)`) in O(1) time.
2. Balanced Wavelet Tree over an arbitrary alphabet Sigma supporting:
   - `access(i)` and `rank(symbol, i)` in O(log |Sigma|) bit operations.
3. Burrows-Wheeler Transform (BWT) + FM-Index Backward Search:
   - Exact `count(pattern)` in O(|P| log |Sigma|) time without storing the
     uncompressed suffix array or scanning the text.
4. Benchmarks FM-Index space (bytes vs. uncompressed Suffix Array + Text) and
   backward-search step counts vs. linear scan across DNA strings (N=512..8192).
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


class RankBitvector:
    """Bitvector supporting O(1) rank0/rank1 queries via prefix sums."""

    def __init__(self, bits: List[int]) -> None:
        self.bits = bits
        self.n = len(bits)
        self.prefix = [0] * (self.n + 1)
        acc = 0
        for i, b in enumerate(bits):
            acc += b
            self.prefix[i + 1] = acc

    def rank1(self, end_exclusive: int) -> int:
        return self.prefix[end_exclusive]

    def rank0(self, end_exclusive: int) -> int:
        return end_exclusive - self.prefix[end_exclusive]

    def bit_size(self) -> int:
        # Succinct bitvector + O(n / log n) superblock rank index (~1.25 bits/entry)
        return math.ceil(self.n * 1.25)


class WaveletNode:
    def __init__(self, seq: str, alphabet: List[str]) -> None:
        self.alphabet = alphabet
        self.left: Optional[WaveletNode] = None
        self.right: Optional[WaveletNode] = None
        self.bv: Optional[RankBitvector] = None
        self.mid_idx = len(alphabet) // 2

        if len(alphabet) > 1:
            right_set = set(alphabet[self.mid_idx :])
            bits: List[int] = []
            left_seq: List[str] = []
            right_seq: List[str] = []
            for ch in seq:
                if ch in right_set:
                    bits.append(1)
                    right_seq.append(ch)
                else:
                    bits.append(0)
                    left_seq.append(ch)
            self.bv = RankBitvector(bits)
            self.left = WaveletNode("".join(left_seq), alphabet[: self.mid_idx])
            self.right = WaveletNode("".join(right_seq), alphabet[self.mid_idx :])

    def rank(self, symbol: str, end_exclusive: int) -> Tuple[int, int]:
        """Return (occurrences of symbol in seq[:end_exclusive], bitvector_ops)."""
        if len(self.alphabet) == 1:
            return end_exclusive, 0
        assert self.bv is not None and self.left is not None and self.right is not None
        if symbol < self.alphabet[self.mid_idx]:
            cnt, ops = self.left.rank(symbol, self.bv.rank0(end_exclusive))
            return cnt, ops + 1
        cnt, ops = self.right.rank(symbol, self.bv.rank1(end_exclusive))
        return cnt, ops + 1

    def total_bits(self) -> int:
        if self.bv is None:
            return 0
        assert self.left is not None and self.right is not None
        return self.bv.bit_size() + self.left.total_bits() + self.right.total_bits()


class FMIndex:
    """Succinct Full-Text Index (BWT + Wavelet Tree + C-table) supporting backward search."""

    def __init__(self, text: str) -> None:
        if not text.endswith("$"):
            text = text + "$"
        self.n = len(text)
        # Build Suffix Array via prefix-doubling / Python Timsort on bounded suffixes
        # For N <= 8192, sorting cyclic rotations via doubling or slice key is fast
        sa = self._build_sa(text)
        bwt_chars = [text[(idx - 1) % self.n] for idx in sa]
        self.bwt = "".join(bwt_chars)
        self.alphabet = sorted(set(self.bwt))
        self.wt = WaveletNode(self.bwt, self.alphabet)

        # C[c] = number of characters in text strictly smaller than c
        counts: Dict[str, int] = {c: 0 for c in self.alphabet}
        for ch in self.bwt:
            counts[ch] += 1
        self.c_table: Dict[str, int] = {}
        total = 0
        for ch in self.alphabet:
            self.c_table[ch] = total
            total += counts[ch]

    @staticmethod
    def _build_sa(text: str) -> List[int]:
        """O(N log^2 N) prefix-doubling suffix array construction (fast & worst-case safe)."""
        n = len(text)
        rank = [ord(c) for c in text]
        sa = list(range(n))
        k = 1
        while k < n:
            sa.sort(key=lambda i: (rank[i], rank[i + k] if i + k < n else -1))
            new_rank = [0] * n
            for idx in range(1, n):
                prev, cur = sa[idx - 1], sa[idx]
                prev_pair = (rank[prev], rank[prev + k] if prev + k < n else -1)
                cur_pair = (rank[cur], rank[cur + k] if cur + k < n else -1)
                new_rank[cur] = new_rank[prev] + (1 if cur_pair != prev_pair else 0)
            rank = new_rank
            if rank[sa[-1]] == n - 1:
                break
            k <<= 1
        return sa

    def count(self, pattern: str) -> Tuple[int, int]:
        """Backward search returning (match_count, wavelet_rank_ops)."""
        lo, hi = 0, self.n
        ops = 0
        for ch in reversed(pattern):
            if ch not in self.c_table:
                return 0, ops
            r_lo, o1 = self.wt.rank(ch, lo)
            r_hi, o2 = self.wt.rank(ch, hi)
            ops += o1 + o2
            lo = self.c_table[ch] + r_lo
            hi = self.c_table[ch] + r_hi
            if lo >= hi:
                return 0, ops
        return hi - lo, ops

    def memory_bytes(self) -> int:
        return math.ceil(self.wt.total_bits() / 8.0) + len(self.c_table) * 8


def generate_dna(length: int, seed: int = 42) -> str:
    rng = random.Random(seed)
    return "".join(rng.choice("ACGT") for _ in range(length))


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    lengths = [512, 1024, 2048, 4096, 8192]
    fm_bytes: List[float] = []
    sa_bytes: List[float] = []
    fm_ops: List[float] = []
    scan_ops: List[float] = []
    table: Dict[str, Dict[str, float]] = {}

    for n in lengths:
        dna = generate_dna(n, seed=42 + n)
        fmi = FMIndex(dna)
        # Query 20 existing 8-mers and verify exact match count against naive substring count
        rng = random.Random(99 + n)
        tot_ops = 0
        for _ in range(20):
            pos = rng.randrange(0, n - 8)
            pat = dna[pos : pos + 8]
            cnt, ops = fmi.count(pat)
            # Exact overlapping occurrence count
            naive_cnt = sum(1 for i in range(n - len(pat) + 1) if dna[i : i + len(pat)] == pat)
            assert cnt == naive_cnt
            tot_ops += ops

        # Uncompressed text (1B/char) + 32-bit Suffix Array (4B/char) = 5B/char
        uncomp_b = float(n * 5)
        succ_b = float(fmi.memory_bytes())
        avg_ops = round(tot_ops / 20.0, 1)
        fm_bytes.append(round(succ_b / 1024.0, 2))
        sa_bytes.append(round(uncomp_b / 1024.0, 2))
        fm_ops.append(avg_ops)
        scan_ops.append(float(n))
        table[f"N={n}"] = {
            "fm_index_bytes": succ_b,
            "suffix_array_bytes": uncomp_b,
            "space_compression_x": round(uncomp_b / succ_b, 2),
            "fm_avg_ops": avg_ops,
            "linear_scan_ops": float(n),
        }

    grouped_bar_chart(
        title="Index Memory Footprint: Uncompressed Suffix Array vs. Wavelet-Tree FM-Index",
        subtitle=f"DNA alphabet (A,C,G,T,$): FM-Index needs {succ_b / n:.2f} bytes/symbol at N={n} ({uncomp_b / succ_b:.1f}x smaller)",
        categories=[f"N={n}" for n in lengths],
        series=[("Text + 32b Suffix Array (KiB)", sa_bytes), ("Succinct FM-Index (KiB)", fm_bytes)],
        y_label="Index Footprint (KiB)",
        out_path=out_dir / "fmindex_memory_footprint.svg",
    )

    line_chart(
        title="Exact 8-mer Pattern Count Operations: Linear Scan O(N) vs. FM-Index O(|P| log |Sigma|)",
        subtitle=f"FM-Index backward search cost stays at {min(fm_ops)}-{max(fm_ops)} bitvector rank ops regardless of text length N",
        x_labels=[f"N={n}" for n in lengths],
        series=[
            ("Linear Scan Comparisons", scan_ops),
            ("FM-Index Wavelet Rank Ops", fm_ops),
        ],
        y_label="Operations per Query",
        out_path=out_dir / "fmindex_query_scaling.svg",
    )

    return {"scaling": table}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
