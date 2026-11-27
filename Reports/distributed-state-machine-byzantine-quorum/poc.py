#!/usr/bin/env python3
"""Byzantine Quorum Systems: Dissemination Quorums (3f+1) vs. Masking Quorums (4f+1).

Implements Malkhi & Reiter's Byzantine Quorum Systems for fault-tolerant registers:
1. Dissemination Quorum System (n = 3f + 1, |Q| = 2f + 1):
   - Any two quorums intersect in >= f + 1 replicas (>= 1 honest replica).
   - Safe for self-verifying (HMAC/signature-authenticated) data, where forged values
     from Byzantine replicas are rejected by signature checks.
   - UNSAFE without signatures: f Byzantine replicas can return a forged higher timestamp
     and fool a reader into accepting corrupted data.
2. Masking Quorum System (n = 4f + 1, |Q| = 3f + 1):
   - Any two quorums intersect in >= 2f + 1 replicas (>= f + 1 honest replicas).
   - Tolerates f Byzantine liars WITHOUT signatures by accepting only values supported
     by >= f + 1 replicas in the read quorum!
3. Benchmarks quorum size, intersection guarantee, and unsigned attack survival across f = 1..5.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

SECRET_KEY = b"quorum-auth-key-2026"


def _sign(ts: int, value: str) -> str:
    return hmac.new(SECRET_KEY, f"{ts}:{value}".encode(), hashlib.sha256).hexdigest()[:16]


@dataclass
class Replica:
    replica_id: int
    byzantine: bool
    ts: int = 0
    value: str = "init"
    sig: str = ""


class ByzantineQuorumRegister:
    """Simulated atomic register over a Dissemination (3f+1) or Masking (4f+1) quorum system."""

    def __init__(self, f: int, mode: str, require_sig: bool, seed: int = 2026) -> None:
        assert mode in ("dissemination", "masking")
        self.f = f
        self.mode = mode
        self.require_sig = require_sig
        self.n = (3 * f + 1) if mode == "dissemination" else (4 * f + 1)
        self.q = (2 * f + 1) if mode == "dissemination" else (3 * f + 1)
        self.rng = random.Random(seed)
        # Last f replicas are Byzantine adversaries
        self.replicas: List[Replica] = [
            Replica(i, byzantine=(i >= self.n - f), ts=0, value="init", sig=_sign(0, "init"))
            for i in range(self.n)
        ]

    def write(self, ts: int, value: str) -> None:
        sig = _sign(ts, value)
        quorum = self.rng.sample(self.replicas, self.q)
        for rep in quorum:
            if not rep.byzantine and ts > rep.ts:
                rep.ts = ts
                rep.value = value
                rep.sig = sig

    def read(self) -> Optional[Tuple[int, str]]:
        """Read from a quorum Q; Byzantine replicas return a forged future timestamp."""
        quorum = self.rng.sample(self.replicas, self.q)
        responses: List[Tuple[int, str, str]] = []
        for rep in quorum:
            if rep.byzantine:
                # Adversary injects a forged high-timestamp corrupted value
                responses.append((999_999, "CORRUPTED", "0000000000000000"))
            else:
                responses.append((rep.ts, rep.value, rep.sig))

        if self.require_sig:
            valid = [(ts, val) for ts, val, sig in responses if _sign(ts, val) == sig]
            if not valid:
                return None
            return max(valid, key=lambda x: x[0])

        if self.mode == "masking":
            # Masking rule: a value is safe iff >= f + 1 replicas in the read quorum return it
            counts: Dict[Tuple[int, str], int] = {}
            for ts, val, _ in responses:
                counts[(ts, val)] = counts.get((ts, val), 0) + 1
            safe = [pair for pair, cnt in counts.items() if cnt >= self.f + 1]
            if not safe:
                return None
            return max(safe, key=lambda x: x[0])

        # Unsigned dissemination: picks highest timestamp -> vulnerable to Byzantine forgery!
        return max(((ts, val) for ts, val, _ in responses), key=lambda x: x[0])


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Attack survival across 50 write/read trials at f = 3
    trials = 50
    modes = [
        ("Dissem (Unsigned)", "dissemination", False),
        ("Dissem (Signed)", "dissemination", True),
        ("Masking (Unsigned)", "masking", False),
    ]
    survival_pcts: List[float] = []
    attack_results: Dict[str, float] = {}
    for label, mode, req_sig in modes:
        reg = ByzantineQuorumRegister(f=3, mode=mode, require_sig=req_sig, seed=2026)
        ok = 0
        for t in range(1, trials + 1):
            val = f"state-{t}"
            reg.write(t, val)
            got = reg.read()
            if got == (t, val):
                ok += 1
        pct = round(100.0 * ok / trials, 1)
        survival_pcts.append(pct)
        attack_results[label] = pct

    # 2. Quorum size and intersection scaling across f = 1..5
    fs = [1, 2, 3, 4, 5]
    dissem_q: List[float] = [float(2 * f + 1) for f in fs]
    masking_q: List[float] = [float(3 * f + 1) for f in fs]
    scaling: Dict[str, Dict[str, int]] = {
        f"f={f}": {
            "dissemination_n": 3 * f + 1,
            "dissemination_q": 2 * f + 1,
            "dissemination_intersection": f + 1,
            "masking_n": 4 * f + 1,
            "masking_q": 3 * f + 1,
            "masking_intersection": 2 * f + 1,
        }
        for f in fs
    }

    bar_chart(
        title="Register Integrity Under f=3 Byzantine Forgery Attack (50 Trials)",
        subtitle="Unsigned Dissemination fails; Signed Dissemination and Unsigned Masking achieve 100% integrity",
        labels=[m[0] for m in modes],
        values=survival_pcts,
        y_label="Valid Read Integrity (%)",
        out_path=out_dir / "quorum_byzantine_integrity.svg",
        colors=["#f43f5e", "#34d399", "#38bdf8"],
    )

    grouped_bar_chart(
        title="Byzantine Quorum Size Scaling: Dissemination (2f+1) vs. Masking (3f+1)",
        subtitle="Masking quorums pay +f replicas per access to guarantee >= f+1 honest nodes in every intersection",
        categories=[f"f={f}" for f in fs],
        series=[("Dissemination |Q|=2f+1", dissem_q), ("Masking |Q|=3f+1", masking_q)],
        y_label="Replicas Contacted per Quorum",
        out_path=out_dir / "quorum_size_scaling.svg",
    )

    return {"attack_integrity_pct_f3": attack_results, "quorum_scaling": scaling}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
