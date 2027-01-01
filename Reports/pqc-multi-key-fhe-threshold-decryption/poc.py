#!/usr/bin/env python3
"""Multi-Key FHE (MK-RLWE) & Threshold Decryption with Smudging Noise Simulator.

Implements:
1. Ring-LWE over R_q = Z_q[X]/(X^d + 1) with a Common Reference String (CRS)
   polynomial a(X) shared across N independent parties.
2. Multi-Key Public Key Aggregation: party i generates (s_i, b_i = -a*s_i + e_i).
   Joint public key is b_joint = sum b_i, corresponding to joint secret s_joint = sum s_i.
3. Homomorphic addition of the parties' ciphertexts, all encrypted under the joint key.
4. Distributed N-of-N Threshold Partial Decryption with Smudging Noise (Noise Flooding):
   each party computes p_i = c_1 * s_i + e_smudge,i. Without smudging noise,
   revealing p_i leaks s_i directly; with B_smudge >> B_eval, statistical
   distance drops as O(B_eval / B_smudge) while preserving exact decryption
   as long as total noise < Delta / 2.
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

RING_D = 16
MOD_Q = 1 << 24  # 16,777,216 (24-bit modulus for flooding headroom)
PLAIN_T = 16     # Plaintext space Z_16
DELTA = MOD_Q // PLAIN_T  # 1,048,576


def center_mod(x: int, q: int = MOD_Q) -> int:
    v = x % q
    return v - q if v >= q // 2 else v


def poly_add(a: Sequence[int], b: Sequence[int], q: int = MOD_Q) -> List[int]:
    return [center_mod(x + y, q) for x, y in zip(a, b)]


def poly_mul(a: Sequence[int], b: Sequence[int], q: int = MOD_Q) -> List[int]:
    d = len(a)
    res = [0] * d
    for i, ai in enumerate(a):
        if ai == 0:
            continue
        for j, bj in enumerate(b):
            if bj == 0:
                continue
            idx = i + j
            if idx < d:
                res[idx] += ai * bj
            else:
                res[idx - d] -= ai * bj
    return [center_mod(v, q) for v in res]


def sample_ternary(rng: random.Random, d: int = RING_D) -> List[int]:
    return [rng.choice((-1, 0, 1)) for _ in range(d)]


def sample_bounded_noise(rng: random.Random, bound: int, d: int = RING_D) -> List[int]:
    return [rng.randint(-bound, bound) for _ in range(d)]


@dataclass
class PartyKey:
    party_id: int
    secret_s: List[int]
    public_b: List[int]


@dataclass
class MKCiphertext:
    c0: List[int]
    c1: List[int]


def keygen_party(party_id: int, crs_a: Sequence[int], rng: random.Random, err_bound: int = 3) -> PartyKey:
    s_i = sample_ternary(rng)
    e_i = sample_bounded_noise(rng, err_bound)
    neg_a_s = [-v for v in poly_mul(crs_a, s_i)]
    b_i = poly_add(neg_a_s, e_i)
    return PartyKey(party_id=party_id, secret_s=s_i, public_b=b_i)


def aggregate_public_keys(parties: Sequence[PartyKey]) -> List[int]:
    acc = [0] * RING_D
    for p in parties:
        acc = poly_add(acc, p.public_b)
    return acc


def encrypt_joint(
    crs_a: Sequence[int],
    b_joint: Sequence[int],
    msg: Sequence[int],
    rng: random.Random,
    err_bound: int = 3,
) -> MKCiphertext:
    """Encrypt plaintext polynomial m in Z_t^d under aggregated joint key (crs_a, b_joint)."""
    u = sample_ternary(rng)
    e0 = sample_bounded_noise(rng, err_bound)
    e1 = sample_bounded_noise(rng, err_bound)
    scaled_m = [(m % PLAIN_T) * DELTA for m in msg]
    c0 = poly_add(poly_add(poly_mul(b_joint, u), e0), scaled_m)
    c1 = poly_add(poly_mul(crs_a, u), e1)
    return MKCiphertext(c0=c0, c1=c1)


def homomorphic_add(ct1: MKCiphertext, ct2: MKCiphertext) -> MKCiphertext:
    return MKCiphertext(c0=poly_add(ct1.c0, ct2.c0), c1=poly_add(ct1.c1, ct2.c1))


def partial_decrypt(
    ct: MKCiphertext,
    party: PartyKey,
    smudge_bound: int,
    rng: random.Random,
) -> List[int]:
    """Party i computes partial decryption share p_i = c1 * s_i + e_smudge,i mod q."""
    e_smudge = sample_bounded_noise(rng, smudge_bound)
    return poly_add(poly_mul(ct.c1, party.secret_s), e_smudge)


def combine_partial_decryptions(ct: MKCiphertext, shares: Sequence[Sequence[int]]) -> Tuple[List[int], int]:
    """Combine c0 + sum(p_i) mod q and round by Delta to recover plaintext mod t."""
    acc = list(ct.c0)
    for sh in shares:
        acc = poly_add(acc, sh)
    decoded: List[int] = []
    max_noise = 0
    for val in acc:
        m = int(round(val / DELTA)) % PLAIN_T
        noise = abs(center_mod(val - m * DELTA))
        max_noise = max(max_noise, noise)
        decoded.append(m)
    return decoded, max_noise


def decryption_noise(ct: MKCiphertext, shares: Sequence[Sequence[int]], msg: Sequence[int]) -> int:
    """Largest distance from Delta * msg; Delta / 2 or more decrypts to a wrong value."""
    acc = list(ct.c0)
    for sh in shares:
        acc = poly_add(acc, sh)
    return max(abs(center_mod(v - m * DELTA)) for v, m in zip(acc, msg))


def run_benchmarks() -> Dict[str, object]:
    """Benchmark Multi-Key FHE threshold decryption across party counts and smudging scales."""
    rng = random.Random(2026)
    crs_a = [center_mod(rng.randrange(MOD_Q)) for _ in range(RING_D)]

    # 1. Scaling by party count N with fixed smudging bound B_smudge = 2^12 (4096)
    party_rows = []
    for n_parties in (2, 4, 8, 16):
        parties = [keygen_party(i, crs_a, rng) for i in range(n_parties)]
        b_joint = aggregate_public_keys(parties)

        # Each party encrypts a secret message; sum all N ciphertexts homomorphically
        msgs = [[rng.randrange(PLAIN_T) for _ in range(RING_D)] for _ in range(n_parties)]
        expected_sum = [sum(m[j] for m in msgs) % PLAIN_T for j in range(RING_D)]

        t0 = time.perf_counter()
        cts = [encrypt_joint(crs_a, b_joint, m, rng) for m in msgs]
        ct_sum = cts[0]
        for ct in cts[1:]:
            ct_sum = homomorphic_add(ct_sum, ct)
        shares = [partial_decrypt(ct_sum, p, smudge_bound=4096, rng=rng) for p in parties]
        decoded, max_noise = combine_partial_decryptions(ct_sum, shares)
        total_ms = (time.perf_counter() - t0) * 1000.0
        assert decoded == expected_sum

        party_rows.append(
            {
                "parties": n_parties,
                "max_noise": max_noise,
                "noise_budget_pct": round(100.0 * max_noise / (DELTA / 2.0), 2),
                "total_ms": round(total_ms, 3),
            }
        )

    # 2. Smudging noise security vs decryption reliability (N=8 parties)
    parties8 = [keygen_party(i, crs_a, rng) for i in range(8)]
    b_joint8 = aggregate_public_keys(parties8)
    m_ref = [rng.randrange(PLAIN_T) for _ in range(RING_D)]
    ct_ref = encrypt_joint(crs_a, b_joint8, m_ref, rng)
    # Estimate raw evaluation noise B_eval (without smudging)
    raw_shares = [partial_decrypt(ct_ref, p, smudge_bound=0, rng=rng) for p in parties8]
    _, b_eval = combine_partial_decryptions(ct_ref, raw_shares)

    smudge_rows = []
    for bits in (8, 10, 12, 14, 16, 17, 18):
        b_smudge = 1 << bits
        ok_trials = 0
        trials = 20
        avg_noise = 0
        for _ in range(trials):
            sh = [partial_decrypt(ct_ref, p, smudge_bound=b_smudge, rng=rng) for p in parties8]
            dec, _ = combine_partial_decryptions(ct_ref, sh)
            if dec == m_ref:
                ok_trials += 1
            avg_noise += decryption_noise(ct_ref, sh, m_ref)
        # Statistical security bits ~ log2(B_smudge / max(B_eval, 1))
        sec_bits = round(math.log2(b_smudge / max(b_eval, 1)), 2)
        smudge_rows.append(
            {
                "smudge_bits": bits,
                "sec_bits": sec_bits,
                "success_rate_pct": round(100.0 * ok_trials / trials, 1),
                "avg_noise": round(avg_noise / trials, 1),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    bar_chart(
        title="Multi-Key FHE Threshold Decryption Noise vs Party Count",
        subtitle="Percentage of Delta/2 decryption budget consumed (B_smudge = 2^12)",
        labels=[f"N={r['parties']}" for r in party_rows],
        values=[r["noise_budget_pct"] for r in party_rows],
        y_label="Noise Budget Used (%)",
        out_path=charts_dir / "mkfhe_party_noise_budget.svg",
    )
    grouped_bar_chart(
        title="Smudging Noise Security vs Decryption Reliability (N=8 Parties)",
        subtitle="From 2^17 the flooding noise of 8 parties passes Delta/2 and decryption starts to fail",
        categories=[f"2^{r['smudge_bits']}" for r in smudge_rows],
        series=[
            ("Success Rate (%)", [r["success_rate_pct"] for r in smudge_rows]),
            ("Flooding Sec (Bits)", [max(r["sec_bits"], 0.0) for r in smudge_rows]),
        ],
        y_label="Percent / Security Bits",
        out_path=charts_dir / "mkfhe_smudging_tradeoff.svg",
    )

    return {
        "delta_half": DELTA // 2,
        "b_eval_ref": b_eval,
        "party_rows": party_rows,
        "smudge_rows": smudge_rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
