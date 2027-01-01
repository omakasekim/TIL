#!/usr/bin/env python3
"""Information Theory & Lossless Compression: Shannon Entropy, Huffman & LZ77.

Implements:
1. Empirical Shannon Entropy H(X) = -sum p(x) log2 p(x) lower-bound estimator.
2. Optimal Prefix-Free Huffman Coder & Decoder using min-heap tree construction.
3. Sliding-Window LZ77 Compressor & Decompressor emitting (offset, length, next_char) tokens.
Benchmarks achieved bits/symbol against Shannon's theoretical entropy limit across
skewed text, repetitive structured logs, and high-entropy random data.
"""

from __future__ import annotations

import heapq
import json
import math
import random
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart


def shannon_entropy(data: bytes) -> float:
    if not data:
        return 0.0
    n = len(data)
    counts = Counter(data)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


# ---------------------------------------------------------------------------
# 1. Optimal Prefix-Free Huffman Coding
# ---------------------------------------------------------------------------

@dataclass
class HuffNode:
    freq: int
    sym: Optional[int] = None
    left: Optional[HuffNode] = None
    right: Optional[HuffNode] = None


def build_huffman_codes(data: bytes) -> Tuple[Dict[int, str], HuffNode]:
    counts = Counter(data)
    heap: List[Tuple[int, int, HuffNode]] = []
    uid = 0
    for sym, freq in sorted(counts.items()):
        heapq.heappush(heap, (freq, uid, HuffNode(freq=freq, sym=sym)))
        uid += 1
    if not heap:
        return {}, HuffNode(freq=0)  # empty input: no symbols, no bits
    if len(heap) == 1:
        _, _, only = heap[0]
        return {only.sym: "0"} if only.sym is not None else {}, only
    while len(heap) > 1:
        f1, _, n1 = heapq.heappop(heap)
        f2, _, n2 = heapq.heappop(heap)
        heapq.heappush(heap, (f1 + f2, uid, HuffNode(freq=f1 + f2, left=n1, right=n2)))
        uid += 1
    root = heap[0][2]
    codes: Dict[int, str] = {}

    def walk(node: HuffNode, prefix: str) -> None:
        if node.sym is not None:
            codes[node.sym] = prefix
            return
        if node.left is not None:
            walk(node.left, prefix + "0")
        if node.right is not None:
            walk(node.right, prefix + "1")

    walk(root, "")
    return codes, root


def huffman_encode(data: bytes) -> Tuple[str, HuffNode]:
    codes, root = build_huffman_codes(data)
    bits = "".join(codes[b] for b in data)
    return bits, root


def huffman_decode(bits: str, root: HuffNode) -> bytes:
    if root.sym is not None:
        return bytes([root.sym] * len(bits))
    out = bytearray()
    node = root
    for bit in bits:
        node = node.left if bit == "0" else node.right  # type: ignore[assignment]
        assert node is not None
        if node.sym is not None:
            out.append(node.sym)
            node = root
    return bytes(out)


# ---------------------------------------------------------------------------
# 2. Sliding-Window LZ77 Compression
# ---------------------------------------------------------------------------

def lz77_compress(data: bytes, window: int = 255, lookahead: int = 31) -> List[Tuple[int, int, Optional[int]]]:
    n = len(data)
    i = 0
    tokens: List[Tuple[int, int, Optional[int]]] = []
    while i < n:
        best_off = 0
        best_len = 0
        start = max(0, i - window)
        max_l = min(lookahead, n - i)
        # Search longest match in sliding window
        for j in range(start, i):
            l = 0
            while l < max_l and data[j + l] == data[i + l]:
                l += 1
            if l > best_len:
                best_len = l
                best_off = i - j
        if best_len >= 3:
            nxt = data[i + best_len] if (i + best_len) < n else None
            tokens.append((best_off, best_len, nxt))
            i += best_len + (1 if nxt is not None else 0)
        else:
            tokens.append((0, 0, data[i]))
            i += 1
    return tokens


def lz77_decompress(tokens: List[Tuple[int, int, Optional[int]]]) -> bytes:
    out = bytearray()
    for off, length, nxt in tokens:
        if length > 0:
            start = len(out) - off
            for k in range(length):
                out.append(out[start + k])
        if nxt is not None:
            out.append(nxt)
    return bytes(out)


def lz77_bit_length(tokens: List[Tuple[int, int, Optional[int]]]) -> int:
    # 1-bit flag: literal = 1 + 8 bits; match = 1 + 8 (offset) + 5 (length) + 8 (next char if present)
    total = 0
    for _, length, nxt in tokens:
        if length > 0:
            total += 1 + 8 + 5 + (8 if nxt is not None else 0)
        else:
            total += 1 + 8
    return total


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)

    corpora = {
        "Skewed English": (b"eeeeeettttaaaaoooiiinnnssshhhrrrddllccuummwwffggyyppbbvkjxqz " * 40),
        "Structured Logs": (b"2026-11-27 INFO service=auth status=200 latency=12ms user=alice\n" * 35),
        "Uniform Random": bytes(rng.getrandbits(8) for _ in range(2000)),
    }

    metrics: Dict[str, Dict[str, float]] = {}
    for name, data in corpora.items():
        h = shannon_entropy(data)
        h_bits, h_root = huffman_encode(data)
        assert huffman_decode(h_bits, h_root) == data
        huff_bps = len(h_bits) / len(data)

        toks = lz77_compress(data, window=255, lookahead=31)
        assert lz77_decompress(toks) == data
        lz_bps = lz77_bit_length(toks) / len(data)

        metrics[name] = {
            "shannon_entropy_bps": round(h, 3),
            "huffman_bps": round(huff_bps, 3),
            "lz77_bps": round(lz_bps, 3),
            "huffman_ratio": round(8.0 / huff_bps, 2),
            "lz77_ratio": round(8.0 / lz_bps, 2),
        }

    cats = list(corpora.keys())
    grouped_bar_chart(
        title="Bits per Symbol: Shannon Entropy H(X) vs. Huffman vs. LZ77",
        subtitle="Huffman hugs single-symbol entropy H(X); LZ77 exploits multi-byte repeats to beat 0th-order H(X)",
        categories=cats,
        series=[
            ("Shannon H(X) (bits/sym)", [metrics[c]["shannon_entropy_bps"] for c in cats]),
            ("Huffman (bits/sym)", [metrics[c]["huffman_bps"] for c in cats]),
            ("LZ77 (bits/sym)", [metrics[c]["lz77_bps"] for c in cats]),
        ],
        y_label="Bits per Symbol (lower is better)",
        out_path=out_dir / "entropy_huffman_lz77_bps.svg",
    )

    grouped_bar_chart(
        title="Lossless Compression Ratio (8-bit Raw / Compressed Size)",
        subtitle="Higher is better: LZ77 excels on repeated log templates while random data is incompressible (~1.0x)",
        categories=cats,
        series=[
            ("Huffman Ratio (x)", [metrics[c]["huffman_ratio"] for c in cats]),
            ("LZ77 Ratio (x)", [metrics[c]["lz77_ratio"] for c in cats]),
        ],
        y_label="Compression Ratio (x)",
        out_path=out_dir / "compression_ratios.svg",
    )

    return {"corpora": metrics}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
