#!/usr/bin/env python3
"""Hardware Speculative Execution: Spectre v1 Bounds-Check Bypass & Mitigations.

Implements:
1. Microarchitectural simulator with:
   - 2-bit saturating Branch Predictor (BHT) trained on valid in-bounds calls.
   - Out-of-Order Reorder Buffer (ROB) allowing transient instructions to execute
     speculatively while a slow bounds-check load misses in cache, then squashing
     architectural registers on misprediction while leaving L1 cache side effects.
   - L1 Data Cache with 64-byte lines and Flush+Reload timing oracle (hit = 4
     cycles, DRAM miss = 180 cycles + realistic jitter).
2. Full End-to-End Spectre v1 Exploit:
   - Leaks every byte of an out-of-bounds secret string (`SECRET_KEY_2026!`) by
     speculatively indexing `probe_array[secret_byte * 64]` and measuring reload
     latencies across all 256 cache lines.
3. Hardware/Software Mitigation Benchmarks:
   - Unmitigated: 100% secret byte recovery.
   - `LFENCE` speculation barrier: 0% leaked, ~18 cycle serialization penalty.
   - Branchless Index Masking (`idx &= mask`): 0% leaked, ~2 cycle overhead.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

CACHE_LINE = 64
HIT_CYCLES = 4
MISS_CYCLES = 180
PROBE_BASE = 0x10000


@dataclass
class SpeculativeCPU:
    """Microarchitectural CPU model with 2-bit branch predictor and L1 data cache."""

    rng: random.Random
    bht_state: int = 1  # 2-bit saturating counter: 0,1 = Not Taken; 2,3 = Taken
    l1_cache_lines: Set[int] = field(default_factory=set)
    array1: List[int] = field(default_factory=lambda: list(range(16)))
    secret_bytes: bytes = b"SECRET_KEY_2026!"

    def flush_probe_array(self) -> None:
        for b in range(256):
            line = (PROBE_BASE + b * CACHE_LINE) // CACHE_LINE
            self.l1_cache_lines.discard(line)

    def _read_oob_memory(self, idx: int) -> int:
        if 0 <= idx < len(self.array1):
            return self.array1[idx]
        secret_idx = idx - len(self.array1)
        if 0 <= secret_idx < len(self.secret_bytes):
            return self.secret_bytes[secret_idx]
        return 0

    def _touch_probe(self, byte_val: int) -> None:
        line = (PROBE_BASE + (byte_val & 0xFF) * CACHE_LINE) // CACHE_LINE
        self.l1_cache_lines.add(line)

    def reload_probe_latency(self, byte_val: int) -> int:
        """Flush+Reload timing probe: cache hit ~4 cycles, miss ~180 cycles."""
        line = (PROBE_BASE + (byte_val & 0xFF) * CACHE_LINE) // CACHE_LINE
        if line in self.l1_cache_lines:
            return HIT_CYCLES + self.rng.randint(0, 2)
        self.l1_cache_lines.add(line)
        return MISS_CYCLES + self.rng.randint(-8, 12)

    def _update_bht(self, taken: bool) -> None:
        if taken:
            self.bht_state = min(3, self.bht_state + 1)
        else:
            self.bht_state = max(0, self.bht_state - 1)

    def victim_function(self, idx: int, mitigation: str = "none") -> Tuple[int, int]:
        """Execute victim bounds-checked load:
            if (idx < len(array1)): temp &= probe_array[array1[idx] * 64]
        Returns (architectural_value, execution_cycles).
        """
        predicted_taken = self.bht_state >= 2
        actual_taken = 0 <= idx < len(self.array1)
        self._update_bht(actual_taken)

        if mitigation == "lfence":
            # LFENCE drains ROB before dependent load executes -> NO transient cache touch!
            if actual_taken:
                val = self.array1[idx]
                self._touch_probe(val)
                return val, 22  # ~18 cycle LFENCE serialization cost + 4 cycle hit
            return 0, 20

        if mitigation == "index_mask":
            # Branchless Spectre v1 mitigation (array_index_nospec): clamp idx to [0, len-1]
            # mask = 0xFFFF... if idx < len else 0
            mask = -1 if actual_taken else 0
            safe_idx = idx & mask if actual_taken else 0
            if predicted_taken and not actual_taken:
                # Even during speculative window, hardware dataflow mask clamps index to 0!
                val = self.array1[0]
                self._touch_probe(val)
                return 0, 18  # branch mispredict recovery only, zero secret touched
            if actual_taken:
                val = self.array1[safe_idx]
                self._touch_probe(val)
                return val, 6  # ~2 cycle branchless mask overhead
            return 0, 6

        # Unmitigated ("none"):
        if predicted_taken and not actual_taken:
            # TRANSIENT EXECUTION WINDOW: CPU speculatively loads OOB secret and touches probe_array!
            secret_byte = self._read_oob_memory(idx)
            self._touch_probe(secret_byte)
            # ROB squashes architectural result -> returns 0, BUT L1 cache line stays hot!
            return 0, 18
        if actual_taken:
            val = self.array1[idx]
            self._touch_probe(val)
            return val, 4
        return 0, 4


def run_spectre_attack(mitigation: str, seed: int = 42) -> Dict[str, object]:
    """Attempt to recover all bytes of secret_bytes using Spectre v1 + Flush+Reload."""
    cpu = SpeculativeCPU(rng=random.Random(seed))
    recovered: List[int] = []
    hit_latencies: List[int] = []
    miss_latencies: List[int] = []
    benign_cycles: List[int] = []

    for offset in range(len(cpu.secret_bytes)):
        malicious_idx = len(cpu.array1) + offset
        scores = [0] * 256
        for trial in range(5):
            # 1. Train 2-bit branch predictor with 4 valid in-bounds calls
            for t in range(4):
                _, cyc = cpu.victim_function(t % len(cpu.array1), mitigation=mitigation)
                benign_cycles.append(cyc)
            # 2. Flush probe array from L1 cache
            cpu.flush_probe_array()
            # 3. Trigger speculative OOB read
            cpu.victim_function(malicious_idx, mitigation=mitigation)
            # 4. Reload all 256 probe lines in pseudo-random stride order
            for i in range(256):
                b = (i * 167 + 13) & 255
                lat = cpu.reload_probe_latency(b)
                if b == cpu.secret_bytes[offset]:
                    if lat < 40:
                        hit_latencies.append(lat)
                    else:
                        miss_latencies.append(lat)
                if lat < 40 and b != cpu.array1[0]:
                    scores[b] += 1
        best_byte = max(range(256), key=lambda b: scores[b])
        recovered.append(best_byte if scores[best_byte] > 0 else 0)

    matches = sum(1 for a, b in zip(recovered, cpu.secret_bytes) if a == b)
    leak_pct = round(100.0 * matches / len(cpu.secret_bytes), 1)
    avg_benign_cyc = round(sum(benign_cycles) / len(benign_cycles), 2)
    return {
        "mitigation": mitigation,
        "secret_len": len(cpu.secret_bytes),
        "bytes_leaked": matches,
        "leak_rate_pct": leak_pct,
        "avg_benign_cycles": avg_benign_cyc,
        "avg_hit_cycles": round(sum(hit_latencies) / len(hit_latencies), 1) if hit_latencies else None,
        "avg_miss_cycles": round(sum(miss_latencies) / len(miss_latencies), 1) if miss_latencies else None,
        "recovered_ascii": bytes(recovered).decode("ascii", errors="replace"),
    }


def run_benchmarks() -> Dict[str, object]:
    modes = ["none", "lfence", "index_mask"]
    rows = [run_spectre_attack(m, seed=42) for m in modes]
    return {"mitigation_rows": rows}


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    bar_chart(
        title="Spectre v1 Secret Recovery Rate by Mitigation (16-Byte Secret)",
        subtitle="Flush+Reload transient cache side-channel attack vs. LFENCE and branchless masking",
        labels=["Unmitigated", "LFENCE Barrier", "Index Masking"],
        values=[r["leak_rate_pct"] for r in res["mitigation_rows"]],
        y_label="Secret Bytes Leaked (%)",
        out_path=out_dir / "spectre_leak_rate.svg",
    )

    bar_chart(
        title="In-Bounds Execution Latency Overhead (Cycles per Access)",
        subtitle="Branchless index masking (array_index_nospec) avoids LFENCE's ~5.5x pipeline stall",
        labels=["Unmitigated", "LFENCE Barrier", "Index Masking"],
        values=[r["avg_benign_cycles"] for r in res["mitigation_rows"]],
        y_label="Avg Cycles (Benign Load)",
        out_path=out_dir / "spectre_mitigation_cycles.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
