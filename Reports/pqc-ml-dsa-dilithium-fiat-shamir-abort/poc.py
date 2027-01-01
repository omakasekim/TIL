#!/usr/bin/env python3
"""ML-DSA (CRYSTALS-Dilithium) Fiat-Shamir with Aborts Simulator.

Implements:
1. Module-LWE polynomial ring R_q = Z_q[X]/(X^n + 1) with real Dilithium prime
   q = 8380417 (n = 32, module rank k = l = 2).
2. ML-DSA KeyGen (A, s1, s2, t = A*s1 + s2), HighBits/LowBits decomposition
   by alpha = 2*gamma2, sparse challenge polynomial c in {-1, 0, 1}^n of weight tau.
3. Fiat-Shamir with Aborts Signing: samples masking y in [-gamma1+1, gamma1],
   computes z = y + c*s1, and aborts/restarts if ||z||_inf >= gamma1 - beta or
   ||LowBits(w - c*s2)||_inf >= gamma2 - beta.
4. Security & Performance Benchmarks:
   - Empirical abort rate & average attempts vs. gamma1 / beta ratio (matching
     theoretical acceptance probability ~ exp(-2*l*n*beta / (2*gamma1))).
   - Side-channel leakage comparison: mean(c*z) correlates strongly with secret
     s1 if aborts are disabled, vs. near-zero leakage with rejection sampling.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

Q = 8380417  # NIST FIPS 204 ML-DSA modulus (2^23 - 2^13 + 1)
N = 32       # Compact ring dimension for fast deterministic PoC
K_DIM = 2
L_DIM = 2
LEAK_SIGNATURES = 300


def center_mod(x: int, q: int = Q) -> int:
    v = x % q
    return v - q if v > q // 2 else v


def poly_add(a: Sequence[int], b: Sequence[int]) -> List[int]:
    return [(x + y) % Q for x, y in zip(a, b)]


def poly_sub(a: Sequence[int], b: Sequence[int]) -> List[int]:
    return [(x - y) % Q for x, y in zip(a, b)]


def poly_mul(a: Sequence[int], b: Sequence[int]) -> List[int]:
    """Negacyclic multiplication in Z_Q[X]/(X^N + 1)."""
    out = [0] * N
    for i, ai in enumerate(a):
        if ai == 0:
            continue
        for j, bj in enumerate(b):
            if bj == 0:
                continue
            idx = i + j
            if idx < N:
                out[idx] += ai * bj
            else:
                out[idx - N] -= ai * bj
    return [v % Q for v in out]


def mat_vec_mul(mat: Sequence[Sequence[Sequence[int]]], vec: Sequence[Sequence[int]]) -> List[List[int]]:
    out: List[List[int]] = []
    for row in mat:
        acc = [0] * N
        for p_a, p_v in zip(row, vec):
            acc = poly_add(acc, poly_mul(p_a, p_v))
        out.append(acc)
    return out


def inf_norm_vec(vec: Sequence[Sequence[int]]) -> int:
    return max(abs(center_mod(c)) for poly in vec for c in poly)


def decompose(r: int, alpha: int) -> Tuple[int, int]:
    """Dilithium Decompose(r, alpha=2*gamma2) -> (r1, r0) with r = r1*alpha + r0 mod Q."""
    r_pos = r % Q
    r0 = r_pos % alpha
    if r0 > alpha // 2:
        r0 -= alpha
    if r_pos - r0 == Q - 1:
        r1 = 0
        r0 -= 1
    else:
        r1 = (r_pos - r0) // alpha
    return r1, r0


def high_bits_vec(vec: Sequence[Sequence[int]], gamma2: int) -> List[List[int]]:
    alpha = 2 * gamma2
    return [[decompose(c, alpha)[0] for c in poly] for poly in vec]


def low_bits_vec(vec: Sequence[Sequence[int]], gamma2: int) -> List[List[int]]:
    alpha = 2 * gamma2
    return [[decompose(c, alpha)[1] for c in poly] for poly in vec]


def sample_challenge(msg: bytes, w1: Sequence[Sequence[int]], tau: int) -> List[int]:
    """Deterministic sparse challenge c in {-1, 0, 1}^N with exactly tau nonzeros."""
    h = hashlib.sha256(msg)
    for poly in w1:
        for coeff in poly:
            h.update(int(coeff).to_bytes(4, "big", signed=True))
    digest = h.digest()
    rng = random.Random(int.from_bytes(digest, "big"))
    c = [0] * N
    positions = rng.sample(range(N), tau)
    for pos in positions:
        c[pos] = rng.choice((-1, 1))
    return c


@dataclass
class MLDSAParams:
    eta: int
    tau: int
    gamma1: int
    gamma2: int

    @property
    def beta(self) -> int:
        return self.tau * self.eta


@dataclass
class MLDSAKeyPair:
    A: List[List[List[int]]]
    s1: List[List[int]]
    s2: List[List[int]]
    t: List[List[int]]


def keygen(params: MLDSAParams, seed: int = 42) -> MLDSAKeyPair:
    rng = random.Random(seed)
    A = [[[rng.randrange(Q) for _ in range(N)] for _ in range(L_DIM)] for _ in range(K_DIM)]
    s1 = [[rng.randint(-params.eta, params.eta) % Q for _ in range(N)] for _ in range(L_DIM)]
    s2 = [[rng.randint(-params.eta, params.eta) % Q for _ in range(N)] for _ in range(K_DIM)]
    As1 = mat_vec_mul(A, s1)
    t = [poly_add(a_i, s_i) for a_i, s_i in zip(As1, s2)]
    return MLDSAKeyPair(A=A, s1=s1, s2=s2, t=t)


def sign(
    kp: MLDSAKeyPair,
    params: MLDSAParams,
    msg: bytes,
    rng: random.Random,
    enable_abort: bool = True,
) -> Tuple[List[List[int]], List[int], int]:
    """Sign message with Fiat-Shamir with Aborts. Returns (z, c, attempts)."""
    attempts = 0
    while True:
        attempts += 1
        y = [[rng.randint(-params.gamma1 + 1, params.gamma1) % Q for _ in range(N)] for _ in range(L_DIM)]
        w = mat_vec_mul(kp.A, y)
        w1 = high_bits_vec(w, params.gamma2)
        c = sample_challenge(msg, w1, params.tau)

        cs1 = [poly_mul(c, s_i) for s_i in kp.s1]
        z = [poly_add(yi, csi) for yi, csi in zip(y, cs1)]

        if not enable_abort:
            return z, c, attempts

        if inf_norm_vec(z) >= params.gamma1 - params.beta:
            continue

        cs2 = [poly_mul(c, s_i) for s_i in kp.s2]
        w_minus_cs2 = [poly_sub(wi, csi) for wi, csi in zip(w, cs2)]
        r0 = low_bits_vec(w_minus_cs2, params.gamma2)
        if max(abs(val) for poly in r0 for val in poly) >= params.gamma2 - params.beta:
            continue

        return z, c, attempts


def verify(kp: MLDSAKeyPair, params: MLDSAParams, msg: bytes, z: Sequence[Sequence[int]], c: Sequence[int]) -> bool:
    if inf_norm_vec(z) >= params.gamma1 - params.beta:
        return False
    Az = mat_vec_mul(kp.A, z)
    ct = [poly_mul(c, ti) for ti in kp.t]
    w_prime = [poly_sub(azi, cti) for azi, cti in zip(Az, ct)]
    w1_prime = high_bits_vec(w_prime, params.gamma2)
    c_check = sample_challenge(msg, w1_prime, params.tau)
    return list(c) == c_check


def measure_secret_leakage(kp: MLDSAKeyPair, params: MLDSAParams, num_sigs: int, enable_abort: bool) -> float:
    """Measure statistical correlation between secret s1[0] and averaged c^T * z.

    Without rejection sampling, z = y + c*s1 leaks s1 directly via E[c^T * z] = tau * s1.
    With Fiat-Shamir with Aborts (||z||_inf < gamma1 - beta), accepted z is uniformly
    distributed on [-(gamma1-beta)+1, gamma1-beta-1], independent of s1.
    """
    rng = random.Random(777 if enable_abort else 888)
    s0_int = [center_mod(v) for v in kp.s1[0]]
    acc = [0.0] * N
    for idx in range(num_sigs):
        # Sample challenge c of weight tau and masking y0 in [-gamma1+1, gamma1]
        while True:
            y0 = [rng.randint(-params.gamma1 + 1, params.gamma1) for _ in range(N)]
            c = [0] * N
            for pos in rng.sample(range(N), params.tau):
                c[pos] = rng.choice((-1, 1))
            cs0 = [center_mod(v) for v in poly_mul([x % Q for x in c], [x % Q for x in s0_int])]
            z0 = [y0[i] + cs0[i] for i in range(N)]
            if (not enable_abort) or max(abs(v) for v in z0) < params.gamma1 - params.beta:
                break
        c_adj = [c[0]] + [-c[N - i] for i in range(1, N)]
        prod = poly_mul([v % Q for v in c_adj], [v % Q for v in z0])
        for i in range(N):
            acc[i] += center_mod(prod[i])
    s0 = [float(v) for v in s0_int]
    dot = sum(a * b for a, b in zip(acc, s0))
    n_acc = math.sqrt(sum(a * a for a in acc)) + 1e-12
    n_s0 = math.sqrt(sum(b * b for b in s0)) + 1e-12
    return abs(dot / (n_acc * n_s0))


def run_benchmarks() -> Dict[str, object]:
    # 1. Sweep gamma1 across tight-to-loose masking bounds (eta=2, tau=6 -> beta=12)
    sweep_rows: List[Dict[str, object]] = []
    for mult in (32, 64, 128, 256):
        gamma1 = mult * 12  # ratio gamma1 / beta = mult
        gamma2 = 95232
        params = MLDSAParams(eta=2, tau=6, gamma1=gamma1, gamma2=gamma2)
        kp = keygen(params, seed=100 + mult)
        rng = random.Random(200 + mult)
        total_attempts = 0
        trials = 40
        for i in range(trials):
            msg = f"msg-{mult}-{i}".encode()
            z, c, att = sign(kp, params, msg, rng, enable_abort=True)
            assert verify(kp, params, msg, z, c)
            assert not verify(kp, params, msg + b"!", z, c)
            total_attempts += att
        emp_attempts = total_attempts / trials
        p_acc_z = (1.0 - params.beta / params.gamma1) ** (L_DIM * N)
        theo_attempts = 1.0 / max(p_acc_z, 1e-9)
        sweep_rows.append(
            {
                "gamma1_over_beta": mult,
                "gamma1": gamma1,
                "empirical_attempts": round(emp_attempts, 2),
                "theoretical_attempts": round(theo_attempts, 2),
                "abort_rate_pct": round(100.0 * (1.0 - 1.0 / emp_attempts), 1),
            }
        )

    # 2. Leakage test (eta=4, tau=6 -> beta=24, gamma1=240): high SNR without aborts vs zero leakage with aborts
    leak_params = MLDSAParams(eta=4, tau=6, gamma1=240, gamma2=95232)
    kp_leak = keygen(leak_params, seed=55)
    cos_with_abort = measure_secret_leakage(kp_leak, leak_params, num_sigs=LEAK_SIGNATURES, enable_abort=True)
    cos_no_abort = measure_secret_leakage(kp_leak, leak_params, num_sigs=LEAK_SIGNATURES, enable_abort=False)

    return {
        "q": Q,
        "n": N,
        "sweep_rows": sweep_rows,
        "leakage_cosine_with_abort": round(cos_with_abort, 4),
        "leakage_cosine_without_abort": round(cos_no_abort, 4),
    }


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    grouped_bar_chart(
        title="ML-DSA Fiat-Shamir with Aborts: Empirical vs. Theoretical Attempts",
        subtitle="Expected signing repetitions before passing ||z||_inf < gamma1 - beta (L*N = 64)",
        categories=[f"g1/b={r['gamma1_over_beta']}" for r in res["sweep_rows"]],
        series=[
            ("Empirical Attempts", [r["empirical_attempts"] for r in res["sweep_rows"]]),
            ("Theoretical 1/p_acc", [r["theoretical_attempts"] for r in res["sweep_rows"]]),
        ],
        y_label="Avg Attempts per Signature",
        out_path=out_dir / "mldsa_abort_attempts.svg",
    )

    bar_chart(
        title=f"Secret Key s1 Leakage (Cosine Alignment Over {LEAK_SIGNATURES} Signatures)",
        subtitle="Rejection sampling eliminates statistical correlation between c^T*z and secret s1",
        labels=["With Aborts (Safe)", "Without Aborts (Leaks s1)"],
        values=[res["leakage_cosine_with_abort"], res["leakage_cosine_without_abort"]],
        y_label="Cosine Similarity with Secret s1",
        out_path=out_dir / "mldsa_secret_leakage.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
