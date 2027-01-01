#!/usr/bin/env python3
"""Graduate Module 04: Systems Security & Applied Cryptography.

Implements and empirically evaluates three graduate security primitives:
1. Timing Side-Channel Leakage Detection (Welch's t-test, dudect methodology):
   Compares early-exit byte comparison vs. constant-time `hmac.compare_digest`
   on secret tokens, computing empirical |t|-statistics (|t| > 4.5 => timing leak).
2. Merkle Audit Tree with O(log N) cryptographic inclusion proofs & tamper detection.
3. Shamir's (k, n) Threshold Secret Sharing over prime field GF(2^61 - 1) using
   Lagrange interpolation (proving k shares recover exact secret while k-1 leak 0 bits).
"""

from __future__ import annotations

import hashlib
import hmac
import itertools
import json
import math
import random
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


# ---------------------------------------------------------------------------
# 1. Timing Side-Channel & Welch's t-test (dudect methodology)
# ---------------------------------------------------------------------------

def insecure_eq(a: bytes, b: bytes) -> bool:
    """Variable-time early-exit comparison (vulnerable to timing side-channel)."""
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x != y:
            return False
    return True


def constant_time_eq(a: bytes, b: bytes) -> bool:
    """Constant-time comparison using hmac.compare_digest."""
    return hmac.compare_digest(a, b)


def welch_t_stat(sample_a: List[float], sample_b: List[float]) -> float:
    na, nb = len(sample_a), len(sample_b)
    ma = sum(sample_a) / na
    mb = sum(sample_b) / nb
    va = sum((x - ma) ** 2 for x in sample_a) / max(na - 1, 1)
    vb = sum((x - mb) ** 2 for x in sample_b) / max(nb - 1, 1)
    denom = math.sqrt(va / na + vb / nb)
    return 0.0 if denom == 0.0 else abs(ma - mb) / denom


def run_timing_leak_experiment(samples: int = 300, length: int = 256) -> Dict[str, float]:
    secret = bytes([0xAA] * length)
    wrong_first = bytes([0x00] + [0xAA] * (length - 1))
    wrong_last = bytes([0xAA] * (length - 1) + [0x00])

    def measure(fn, candidate: bytes) -> List[float]:
        out = []
        for _ in range(samples):
            t0 = time.perf_counter_ns()
            for _ in range(40):
                fn(secret, candidate)
            out.append(float(time.perf_counter_ns() - t0))
        return out

    t_insec = welch_t_stat(measure(insecure_eq, wrong_first), measure(insecure_eq, wrong_last))
    t_ct = welch_t_stat(measure(constant_time_eq, wrong_first), measure(constant_time_eq, wrong_last))
    return {
        "insecure_welch_t": round(t_insec, 2),
        "constant_time_welch_t": round(t_ct, 2),
        "leak_threshold_t": 4.5,
    }


# ---------------------------------------------------------------------------
# 2. Merkle Audit Tree & O(log N) Inclusion Proofs
# ---------------------------------------------------------------------------

def _sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


class MerkleTree:
    """RFC 6962 tree: an unpaired node moves up unchanged.

    Hashing it with a copy of itself instead would give [a, b, c] and [a, b, c, c] one root.
    """

    def __init__(self, leaves: List[bytes]) -> None:
        if not leaves:
            raise ValueError("MerkleTree requires at least one leaf")
        self.levels: List[List[bytes]] = [[_sha256(b"\x00" + x) for x in leaves]]
        while len(self.levels[-1]) > 1:
            cur = self.levels[-1]
            nxt: List[bytes] = []
            for i in range(0, len(cur), 2):
                nxt.append(_sha256(b"\x01" + cur[i] + cur[i + 1]) if i + 1 < len(cur) else cur[i])
            self.levels.append(nxt)

    @property
    def root(self) -> bytes:
        return self.levels[-1][0]

    def proof(self, index: int) -> List[Tuple[str, bytes]]:
        if not 0 <= index < len(self.levels[0]):
            raise IndexError(f"No leaf {index}")
        path: List[Tuple[str, bytes]] = []
        idx = index
        for lvl in self.levels[:-1]:
            if idx % 2 == 1:
                path.append(("L", lvl[idx - 1]))
            elif idx + 1 < len(lvl):
                path.append(("R", lvl[idx + 1]))
            idx //= 2
        return path

    @staticmethod
    def verify(leaf: bytes, proof: List[Tuple[str, bytes]], expected_root: bytes) -> bool:
        h = _sha256(b"\x00" + leaf)
        for side, sib in proof:
            h = _sha256(b"\x01" + (h + sib if side == "R" else sib + h))
        return hmac.compare_digest(h, expected_root)


# ---------------------------------------------------------------------------
# 3. Shamir (k, n) Secret Sharing over Mersenne Prime Field GF(2^61 - 1)
# ---------------------------------------------------------------------------

PRIME = (1 << 61) - 1


def shamir_split(secret: int, k: int, n: int, seed: Optional[int] = None) -> List[Tuple[int, int]]:
    """Split `secret` into n shares. A fixed `seed` makes the shares predictable: for tests only."""
    assert 1 <= k <= n and 0 <= secret < PRIME
    rng = random.SystemRandom() if seed is None else random.Random(seed)
    # Zero must be possible: without it, k - 1 shares would rule out some secrets
    coeffs = [secret] + [rng.randrange(PRIME) for _ in range(k - 1)]
    shares: List[Tuple[int, int]] = []
    for x in range(1, n + 1):
        y = 0
        for c in reversed(coeffs):
            y = (y * x + c) % PRIME
        shares.append((x, y))
    return shares


def shamir_reconstruct(shares: List[Tuple[int, int]]) -> int:
    total = 0
    for i, (xi, yi) in enumerate(shares):
        num, den = 1, 1
        for j, (xj, _) in enumerate(shares):
            if i != j:
                num = (num * (-xj)) % PRIME
                den = (den * (xi - xj)) % PRIME
        lagrange = (num * pow(den, PRIME - 2, PRIME)) % PRIME
        total = (total + yi * lagrange) % PRIME
    return total


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    timing = run_timing_leak_experiment(samples=250, length=256)

    bar_chart(
        title="Timing Side-Channel Detection (Welch's |t|-Statistic, dudect)",
        subtitle="Threshold |t| > 4.5 flags statistically significant secret-dependent timing leakage",
        labels=["Variable-Time Eq", "Constant-Time Eq", "Leak Threshold"],
        values=[timing["insecure_welch_t"], timing["constant_time_welch_t"], timing["leak_threshold_t"]],
        y_label="Welch |t|-statistic",
        out_path=out_dir / "timing_sidechannel_ttest.svg",
        colors=["#f43f5e", "#34d399", "#f59e0b"],
    )

    leaf_counts = [16, 64, 256, 1024, 4096]
    proof_bytes = []
    for n in leaf_counts:
        mt = MerkleTree([f"log-{i}".encode() for i in range(n)])
        proof_bytes.append(float(len(mt.proof(n // 2)) * 32))

    line_chart(
        title="Merkle Audit Log Inclusion Proof Size Scaling (O(log N))",
        subtitle="Cryptographic proof size grows logarithmically (32 bytes per tree level) across 16 to 4,096 entries",
        x_labels=[str(n) for n in leaf_counts],
        series=[("Inclusion Proof Size (bytes)", proof_bytes)],
        y_label="Proof Size (bytes)",
        out_path=out_dir / "merkle_proof_scaling.svg",
    )

    secret = 0x1337CAFEBABE
    shares = shamir_split(secret, k=3, n=5)
    recovered = all(shamir_reconstruct(list(trio)) == secret for trio in itertools.combinations(shares, 3))
    assert recovered

    return {
        "timing_sidechannel": timing,
        "merkle_proof_bytes_4096": proof_bytes[-1],
        "shamir_3of5_verified": recovered,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
