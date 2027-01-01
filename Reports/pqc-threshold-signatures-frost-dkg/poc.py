#!/usr/bin/env python3
"""FROST Threshold Schnorr Signatures & Distributed Key Generation (DKG).

Implements from scratch using only Python's standard library:
1. Schnorr group G of prime order q = 2^61 - 1 in Z_p^* (p = 52q + 1, 67 bits). This is
   a toy size for fast discrete-log group operations; it gives no real security.
2. 2-Round FROST Distributed Key Generation (Pedersen DKG + Feldman VSS):
   each participant commits to a degree-(t-1) polynomial, proves that it knows
   its constant term (which stops rogue keys), distributes secret shares,
   verifies received shares against commitments, and derives the joint
   group public key Y without any trusted dealer.
3. 2-Round FROST Threshold Signing with binding factors rho_i = H_1(i, m, B)
   preventing Wagner/Drijvers concurrent-session forgeries:
   any t-of-n quorum produces a standard single-key Schnorr signature (R, z)
   indistinguishable from a single-party signature.
4. Misbehaving signer attribution (identifying corrupted share z_i) and
   benchmarks across (t, n) configurations.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


def _is_prime(n: int) -> bool:
    if n < 2:
        return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n == p:
            return True
        if n % p == 0:
            return False
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if a >= n:
            continue
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = (x * x) % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _init_schnorr_group() -> Tuple[int, int, int]:
    """Return (p, q, g): the smallest prime p = k*q + 1 with even k, and g of order q."""
    q = (1 << 61) - 1  # Mersenne prime 2305843009213693951
    k = 2
    while True:
        p = k * q + 1
        if _is_prime(p):
            for h in range(2, 100):
                g = pow(h, k, p)
                if g != 1:
                    return p, q, g
        k += 2


P_MOD, Q_ORDER, GEN = _init_schnorr_group()
SIG_BYTES = (P_MOD.bit_length() + 7) // 8 + (Q_ORDER.bit_length() + 7) // 8  # R and z


def h_scalar(tag: str, *parts: object) -> int:
    h = hashlib.sha256(tag.encode())
    for pt in parts:
        h.update(str(pt).encode())
        h.update(b"|")
    return int.from_bytes(h.digest(), "big") % Q_ORDER


def g_exp(e: int) -> int:
    return pow(GEN, e % Q_ORDER, P_MOD)


def prove_secret(pid: int, secret: int, rng: random.Random) -> Tuple[int, int]:
    """Schnorr proof of knowledge of `secret` for g^secret, bound to the participant ID."""
    k = rng.randrange(1, Q_ORDER)
    r_commit = g_exp(k)
    c = h_scalar("FROST-DKG-POK", pid, g_exp(secret), r_commit)
    return r_commit, (k + secret * c) % Q_ORDER


def verify_secret_proof(pid: int, public: int, proof: Tuple[int, int]) -> bool:
    r_commit, mu = proof
    c = h_scalar("FROST-DKG-POK", pid, public, r_commit)
    return g_exp(mu) == (r_commit * pow(public, c, P_MOD)) % P_MOD


def lagrange_coeff(participant_id: int, quorum: List[int]) -> int:
    """Lagrange interpolation coefficient lambda_i(0) for participant_id in quorum."""
    num = 1
    den = 1
    for j in quorum:
        if j == participant_id:
            continue
        num = (num * (-j)) % Q_ORDER
        den = (den * (participant_id - j)) % Q_ORDER
    return (num * pow(den, Q_ORDER - 2, Q_ORDER)) % Q_ORDER


# --- FROST Distributed Key Generation (Pedersen DKG + Feldman VSS) ---


@dataclass
class DKGParticipant:
    pid: int
    secret_share: int
    public_share: int
    group_pubkey: int


def run_frost_dkg(t: int, n: int, rng: random.Random) -> Tuple[List[DKGParticipant], int]:
    """Run 2-round FROST DKG for threshold t out of n participants."""
    assert 1 <= t <= n
    # Round 1: Each participant i samples degree-(t-1) polynomial f_i(x) and broadcasts commitments C_{i,k}
    # with a proof of knowledge of f_i(0), so no one can choose a key as a function of the others' keys
    polys: Dict[int, List[int]] = {}
    commitments: Dict[int, List[int]] = {}
    proofs: Dict[int, Tuple[int, int]] = {}
    for i in range(1, n + 1):
        coeffs = [rng.randrange(1, Q_ORDER) for _ in range(t)]
        polys[i] = coeffs
        commitments[i] = [g_exp(c) for c in coeffs]
        proofs[i] = prove_secret(i, coeffs[0], rng)
    for i in range(1, n + 1):
        if not verify_secret_proof(i, commitments[i][0], proofs[i]):
            raise ValueError(f"Proof of knowledge failed for participant {i}")

    # Round 2: Secret share distribution & Feldman VSS verification
    participants: List[DKGParticipant] = []
    group_pk = 1
    for i in range(1, n + 1):
        group_pk = (group_pk * commitments[i][0]) % P_MOD

    for j in range(1, n + 1):
        s_j = 0
        for i in range(1, n + 1):
            # Evaluate f_i(j)
            val = 0
            for c in reversed(polys[i]):
                val = (val * j + c) % Q_ORDER
            # Verify g^{val} == prod_{k=0}^{t-1} C_{i,k}^{j^k}
            lhs = g_exp(val)
            rhs = 1
            j_pow = 1
            for ck in commitments[i]:
                rhs = (rhs * pow(ck, j_pow, P_MOD)) % P_MOD
                j_pow = (j_pow * j) % Q_ORDER
            if lhs != rhs:
                raise ValueError(f"Feldman VSS failed for dealer {i} -> recipient {j}")
            s_j = (s_j + val) % Q_ORDER
        participants.append(
            DKGParticipant(pid=j, secret_share=s_j, public_share=g_exp(s_j), group_pubkey=group_pk)
        )
    return participants, group_pk


# --- FROST 2-Round Threshold Signing ---


@dataclass
class NonceCommitment:
    pid: int
    D: int
    E: int


@dataclass
class FrostSignature:
    R: int
    z: int


def frost_sign_and_aggregate(
    quorum_parts: List[DKGParticipant],
    message: bytes,
    rng: random.Random,
    corrupt_pid: Optional[int] = None,
) -> Tuple[Optional[FrostSignature], Optional[int]]:
    """Run FROST signing over `quorum_parts`.
    Returns (signature, None) on success, or (None, culprit_pid) if a signer sent an invalid share.
    Raises ValueError if all shares are valid but the quorum is smaller than the threshold.
    """
    quorum_ids = [p.pid for p in quorum_parts]

    # Round 1 (preprocessable): generate hiding/binding nonce pairs (d_i, e_i) and commitments (D_i, E_i)
    nonces: Dict[int, Tuple[int, int]] = {}
    commit_list: List[NonceCommitment] = []
    for p in quorum_parts:
        d_i = rng.randrange(1, Q_ORDER)
        e_i = rng.randrange(1, Q_ORDER)
        nonces[p.pid] = (d_i, e_i)
        commit_list.append(NonceCommitment(p.pid, g_exp(d_i), g_exp(e_i)))

    # Compute per-signer binding factor rho_i = H1(i, m, B) and group commitment R
    b_enc = [(c.pid, c.D, c.E) for c in commit_list]
    rhos: Dict[int, int] = {}
    R_group = 1
    R_indiv: Dict[int, int] = {}
    for c in commit_list:
        rho_i = h_scalar("FROST-RHO", c.pid, message.hex(), b_enc)
        rhos[c.pid] = rho_i
        r_i = (c.D * pow(c.E, rho_i, P_MOD)) % P_MOD
        R_indiv[c.pid] = r_i
        R_group = (R_group * r_i) % P_MOD

    group_pk = quorum_parts[0].group_pubkey
    challenge = h_scalar("FROST-CHAL", R_group, group_pk, message.hex())

    # Round 2: Each signer computes signature share z_i = d_i + e_i*rho_i + lambda_i * s_i * c mod q
    shares: Dict[int, int] = {}
    for p in quorum_parts:
        d_i, e_i = nonces[p.pid]
        lam_i = lagrange_coeff(p.pid, quorum_ids)
        z_i = (d_i + e_i * rhos[p.pid] + lam_i * p.secret_share * challenge) % Q_ORDER
        if corrupt_pid is not None and p.pid == corrupt_pid:
            z_i = (z_i + 1) % Q_ORDER
        shares[p.pid] = z_i

    # Coordinator verifies each share before aggregation: g^{z_i} == R_i * Y_i^{c * lambda_i}
    for p in quorum_parts:
        lam_i = lagrange_coeff(p.pid, quorum_ids)
        lhs = g_exp(shares[p.pid])
        rhs = (R_indiv[p.pid] * pow(p.public_share, (challenge * lam_i) % Q_ORDER, P_MOD)) % P_MOD
        if lhs != rhs:
            return None, p.pid

    sig = FrostSignature(R=R_group, z=sum(shares.values()) % Q_ORDER)
    if not schnorr_verify(group_pk, message, sig):
        raise ValueError(f"{len(quorum_parts)} signers are fewer than the threshold (or repeated)")
    return sig, None


def schnorr_verify(group_pk: int, message: bytes, sig: FrostSignature) -> bool:
    """Standard single-key Schnorr verification: g^z == R * Y^c, for z and R in their normal range."""
    if not (0 <= sig.z < Q_ORDER and 0 < sig.R < P_MOD):
        return False
    c = h_scalar("FROST-CHAL", sig.R, group_pk, message.hex())
    lhs = g_exp(sig.z)
    rhs = (sig.R * pow(group_pk, c, P_MOD)) % P_MOD
    return lhs == rhs


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    configs = [(2, 3), (3, 5), (5, 9), (7, 13), (11, 21)]
    rows: List[Dict[str, object]] = []
    msg = b"FROST threshold governance transaction #2026"

    for t, n in configs:
        t0 = time.perf_counter()
        parts, group_pk = run_frost_dkg(t, n, rng)
        dkg_ms = (time.perf_counter() - t0) * 1000.0

        quorum = parts[:t]
        t0 = time.perf_counter()
        sig, culprit = frost_sign_and_aggregate(quorum, msg, rng)
        sign_ms = (time.perf_counter() - t0) * 1000.0
        assert sig is not None and culprit is None

        t0 = time.perf_counter()
        ok = schnorr_verify(group_pk, msg, sig)
        verify_ms = (time.perf_counter() - t0) * 1000.0
        assert ok

        # Test misbehaving signer attribution
        bad_sig, caught = frost_sign_and_aggregate(quorum, msg, rng, corrupt_pid=quorum[-1].pid)
        assert bad_sig is None and caught == quorum[-1].pid

        rows.append(
            {
                "config": f"{t}-of-{n}",
                "t": t,
                "n": n,
                "dkg_ms": round(dkg_ms, 2),
                "sign_ms": round(sign_ms, 2),
                "verify_ms": round(verify_ms, 3),
                "sig_bytes": SIG_BYTES,  # Constant size (R, z) independent of t, n
                "culprit_attributed": caught == quorum[-1].pid,
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="FROST DKG vs. 2-Round Threshold Signing Latency",
        subtitle="Pedersen DKG scales O(n^2*t) while signing scales O(t) and verification is O(1)",
        x_labels=[str(r["config"]) for r in rows],
        series=[
            ("Pedersen DKG (ms)", [float(r["dkg_ms"]) for r in rows]),
            ("Threshold Sign (ms)", [float(r["sign_ms"]) for r in rows]),
        ],
        y_label="Latency (ms)",
        out_path=charts_dir / "frost_dkg_vs_sign.svg",
    )

    grouped_bar_chart(
        title="FROST Signing vs. Single-Key Schnorr Verification Latency",
        subtitle="Verifier cost remains constant regardless of threshold quorum size t",
        categories=[str(r["config"]) for r in rows],
        series=[
            ("Sign + Aggregate (ms)", [float(r["sign_ms"]) for r in rows]),
            ("Schnorr Verify (ms)", [float(r["verify_ms"]) for r in rows]),
        ],
        y_label="Latency (ms)",
        out_path=charts_dir / "frost_sign_vs_verify.svg",
    )

    return {"group_order_q": Q_ORDER, "benchmarks": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
