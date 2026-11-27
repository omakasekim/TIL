#!/usr/bin/env python3
"""Verifiable Secret Sharing (Feldman VSS) & Pedersen Distributed Key Generation (DKG).

Implements from scratch using only Python's standard library:
1. Safe-prime multiplicative subgroup G_q of order q in Z_p* (p = 2q + 1, 128-bit
   deterministic safe prime) with independent generators g and h (hash-to-group,
   so log_g(h) is unknown).
2. Feldman VSS: degree-(t-1) polynomial over Z_q, public commitments C_k = g^{a_k} mod p,
   non-interactive share verification g^{s_j} == prod_k C_k^{j^k} mod p, and exact
   Lagrange interpolation reconstruction from any t valid shares.
3. Pedersen VSS & Byzantine-Tolerant Pedersen DKG:
   - Each participant i deals blinded polynomials (f_i(x), r_i(x)) with
     information-theoretically hiding commitments C_{i,k} = g^{a_{i,k}} * h^{b_{i,k}} mod p.
   - Complaint & disqualification protocol catches Byzantine dealers sending
     corrupted shares and forms the qualified set QUAL.
   - Joint public key Y = prod_{i in QUAL} g^{a_{i,0}} mod p matches g^S where
     S = sum_{i in QUAL} a_{i,0} mod q is reconstructed via Lagrange interpolation
     without any single dealer ever knowing S.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


def _is_probable_prime(n: int) -> bool:
    if n < 2:
        return False
    small_primes = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)
    for sp in small_primes:
        if n == sp:
            return True
        if n % sp == 0:
            return False
    d = n - 1
    s = 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in (2, 3, 5, 7, 11, 13, 17, 19, 23):
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _find_safe_prime(bits: int = 128) -> Tuple[int, int, int, int]:
    """Deterministically find safe prime p = 2q + 1 and two generators g, h of G_q."""
    q = (1 << (bits - 2)) + 1
    if q % 2 == 0:
        q += 1
    while True:
        if _is_probable_prime(q):
            p = 2 * q + 1
            if _is_probable_prime(p):
                break
        q += 2

    # Generator g of order-q subgroup: take 2^2 mod p (quadratic residue != 1)
    g = pow(2, 2, p)
    assert g != 1 and pow(g, q, p) == 1

    # Independent generator h via hash-to-group so discrete log log_g(h) is unknown
    ctr = 0
    while True:
        digest = hashlib.sha256(f"PEDERSEN_H_GEN_{ctr}".encode()).digest()
        cand = int.from_bytes(digest, "big") % (p - 2) + 2
        h = pow(cand, 2, p)
        if h != 1 and h != g and pow(h, q, p) == 1:
            break
        ctr += 1
    return p, q, g, h


P, Q, G, H = _find_safe_prime(128)


def eval_poly(coeffs: List[int], x: int, mod: int) -> int:
    acc = 0
    for c in reversed(coeffs):
        acc = (acc * x + c) % mod
    return acc


def lagrange_reconstruct_at_zero(points: List[Tuple[int, int]], mod: int) -> int:
    """Reconstruct f(0) mod `mod` from t points (x_i, y_i) via Lagrange interpolation."""
    secret = 0
    for i, (xi, yi) in enumerate(points):
        num = 1
        den = 1
        for j, (xj, _) in enumerate(points):
            if i != j:
                num = (num * (-xj)) % mod
                den = (den * (xi - xj)) % mod
        lam = (num * pow(den, -1, mod)) % mod
        secret = (secret + yi * lam) % mod
    return secret


# --- Feldman Verifiable Secret Sharing ---


@dataclass
class FeldmanDeal:
    commitments: List[int]
    shares: Dict[int, int]


def feldman_deal(secret: int, t: int, n: int, rng: random.Random) -> FeldmanDeal:
    coeffs = [secret % Q] + [rng.randrange(1, Q) for _ in range(t - 1)]
    commitments = [pow(G, a, P) for a in coeffs]
    shares = {j: eval_poly(coeffs, j, Q) for j in range(1, n + 1)}
    return FeldmanDeal(commitments=commitments, shares=shares)


def feldman_verify_share(j: int, share: int, commitments: List[int]) -> bool:
    lhs = pow(G, share, P)
    rhs = 1
    jp = 1
    for ck in commitments:
        rhs = (rhs * pow(ck, jp, P)) % P
        jp = (jp * j) % Q
    return lhs == rhs


# --- Pedersen VSS & Byzantine-Tolerant Pedersen DKG ---


@dataclass
class PedersenDealerRound:
    dealer_id: int
    a0_commit_g: int  # g^{a_{i,0}} revealed for public key derivation
    commitments: List[int]  # C_{i,k} = g^{a_{i,k}} * h^{b_{i,k}} mod p
    s_shares: Dict[int, int]  # f_i(j)
    r_shares: Dict[int, int]  # r_i(j)
    secret_contrib: int  # a_{i,0} (private to dealer)


def pedersen_verify_share(j: int, s_ij: int, r_ij: int, commitments: List[int]) -> bool:
    lhs = (pow(G, s_ij, P) * pow(H, r_ij, P)) % P
    rhs = 1
    jp = 1
    for ck in commitments:
        rhs = (rhs * pow(ck, jp, P)) % P
        jp = (jp * j) % Q
    return lhs == rhs


def run_pedersen_dkg(
    t: int,
    n: int,
    byzantine_dealers: Set[int],
    rng: random.Random,
) -> Dict[str, object]:
    """Execute full (t, n) Pedersen DKG with complaint/disqualification & reconstruction test."""
    t_deal0 = time.perf_counter()
    rounds: Dict[int, PedersenDealerRound] = {}
    for i in range(1, n + 1):
        a_coeffs = [rng.randrange(1, Q) for _ in range(t)]
        b_coeffs = [rng.randrange(1, Q) for _ in range(t)]
        commits = [(pow(G, a, P) * pow(H, b, P)) % P for a, b in zip(a_coeffs, b_coeffs)]
        s_shares = {j: eval_poly(a_coeffs, j, Q) for j in range(1, n + 1)}
        r_shares = {j: eval_poly(b_coeffs, j, Q) for j in range(1, n + 1)}
        if i in byzantine_dealers:
            # Byzantine dealer corrupts share sent to participant 1 (or 2 if i == 1)
            victim = 2 if i == 1 else 1
            s_shares[victim] = (s_shares[victim] + 1) % Q
        rounds[i] = PedersenDealerRound(
            dealer_id=i,
            a0_commit_g=pow(G, a_coeffs[0], P),
            commitments=commits,
            s_shares=s_shares,
            r_shares=r_shares,
            secret_contrib=a_coeffs[0],
        )
    deal_ms = (time.perf_counter() - t_deal0) * 1000.0

    # Verification & Complaint Phase
    t_ver0 = time.perf_counter()
    disqualified: Set[int] = set()
    complaints = 0
    for i in range(1, n + 1):
        rd = rounds[i]
        for j in range(1, n + 1):
            if not pedersen_verify_share(j, rd.s_shares[j], rd.r_shares[j], rd.commitments):
                complaints += 1
                disqualified.add(i)
                break
    verify_ms = (time.perf_counter() - t_ver0) * 1000.0

    qual = [i for i in range(1, n + 1) if i not in disqualified]
    assert len(qual) >= t

    # Aggregate final secret shares and joint public key Y = prod_{i in QUAL} g^{a_{i,0}}
    final_shares = {j: sum(rounds[i].s_shares[j] for i in qual) % Q for j in range(1, n + 1)}
    joint_pk = 1
    for i in qual:
        joint_pk = (joint_pk * rounds[i].a0_commit_g) % P

    # Reconstruct joint secret from arbitrary t participants and verify g^S == Y
    t_rec0 = time.perf_counter()
    subset = [(j, final_shares[j]) for j in range(1, t + 1)]
    reconstructed_secret = lagrange_reconstruct_at_zero(subset, Q)
    reconstruct_ms = (time.perf_counter() - t_rec0) * 1000.0

    expected_secret = sum(rounds[i].secret_contrib for i in qual) % Q
    assert reconstructed_secret == expected_secret
    assert pow(G, reconstructed_secret, P) == joint_pk

    return {
        "t": t,
        "n": n,
        "byzantine_injected": len(byzantine_dealers),
        "disqualified": sorted(disqualified),
        "complaints": complaints,
        "qual_size": len(qual),
        "pk_verified": pow(G, reconstructed_secret, P) == joint_pk,
        "deal_ms": round(deal_ms, 2),
        "verify_ms": round(verify_ms, 2),
        "reconstruct_ms": round(reconstruct_ms, 3),
    }


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    configs = [(3, 5), (5, 9), (7, 13), (9, 17)]
    dkg_rows: List[Dict[str, object]] = []
    vss_compare: List[Dict[str, object]] = []

    for t, n in configs:
        # Inject 1 Byzantine dealer in every committee
        res = run_pedersen_dkg(t, n, byzantine_dealers={n}, rng=rng)
        assert res["disqualified"] == [n]
        dkg_rows.append(res)

        # Single-dealer Feldman vs. Pedersen share verification latency (all n shares)
        secret = rng.randrange(1, Q)
        f_deal = feldman_deal(secret, t, n, rng)
        t0 = time.perf_counter()
        assert all(feldman_verify_share(j, f_deal.shares[j], f_deal.commitments) for j in range(1, n + 1))
        f_ms = (time.perf_counter() - t0) * 1000.0

        a_c = [secret] + [rng.randrange(1, Q) for _ in range(t - 1)]
        b_c = [rng.randrange(1, Q) for _ in range(t)]
        p_com = [(pow(G, a, P) * pow(H, b, P)) % P for a, b in zip(a_c, b_c)]
        p_s = {j: eval_poly(a_c, j, Q) for j in range(1, n + 1)}
        p_r = {j: eval_poly(b_c, j, Q) for j in range(1, n + 1)}
        t0 = time.perf_counter()
        assert all(pedersen_verify_share(j, p_s[j], p_r[j], p_com) for j in range(1, n + 1))
        p_ms = (time.perf_counter() - t0) * 1000.0

        vss_compare.append(
            {
                "config": f"({t},{n})",
                "feldman_verify_ms": round(f_ms, 3),
                "pedersen_verify_ms": round(p_ms, 3),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Pedersen DKG Phase Latency Across Committee Sizes (128-bit Safe Prime)",
        subtitle="Dealing + Pedersen commitments vs. O(n^2) share verification (1 Byzantine dealer caught)",
        categories=[f"({r['t']},{r['n']})" for r in dkg_rows],
        series=[
            ("Deal & Commit (ms)", [float(r["deal_ms"]) for r in dkg_rows]),
            ("Verify & Disqualify (ms)", [float(r["verify_ms"]) for r in dkg_rows]),
        ],
        y_label="Time (ms)",
        out_path=charts_dir / "dkg_phase_latency.svg",
    )

    line_chart(
        title="Single-Dealer Share Verification: Feldman VSS vs. Pedersen VSS",
        subtitle="Total verification time for all n participant shares over 128-bit subgroup G_q",
        x_labels=[str(r["config"]) for r in vss_compare],
        series=[
            ("Feldman VSS (ms)", [float(r["feldman_verify_ms"]) for r in vss_compare]),
            ("Pedersen VSS (ms)", [float(r["pedersen_verify_ms"]) for r in vss_compare]),
        ],
        y_label="Verify Time (ms)",
        out_path=charts_dir / "vss_vs_pedersen_overhead.svg",
    )

    return {
        "prime_bits": P.bit_length(),
        "dkg_benchmarks": dkg_rows,
        "vss_comparison": vss_compare,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
