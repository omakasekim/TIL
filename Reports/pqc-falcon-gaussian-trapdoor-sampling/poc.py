#!/usr/bin/env python3
"""FALCON / GPV Lattice Trapdoor & Discrete Gaussian Sampling Simulator.

Implements:
1. NTRU Lattice Trapdoor Generation over Z[X]/(X^d + 1) (d = 4, q = 12289):
   finds short polynomials (f, g) and solves the NTRU equation f*G - g*F = q
   to form the 2d x 2d secret trapdoor basis B = [[g, -f], [G, -F]] and public
   key h = g * f^{-1} mod q.
2. Gram-Schmidt Orthogonalization (GSO) of B, computing orthogonal norms
   ||b_i*|| that govern the smoothing parameter and Gaussian sampling width.
3. GPV / Klein Randomized Nearest-Plane Discrete Gaussian Sampler vs.
   Deterministic Babai Nearest-Plane Rounding for signing messages (producing
   short lattice vector s = (s1, s2) with s1 + s2*h == hash mod q).
4. Benchmarks: compares signature Euclidean norm ||s||_2 and secret-basis
   covariance leakage (anisotropy / condition number of signature covariance
   matrix: Babai rounding leaks the secret parallelepiped while Klein/GPV
   produces near-isotropic spherical Gaussians).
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

Q_FALCON = 12289  # Real FALCON prime modulus (q = 12*1024 + 1)
DIM = 4           # Compact cyclotomic degree X^4 + 1 (8x8 NTRU lattice)


def poly_add_q(a: Sequence[int], b: Sequence[int], q: int = Q_FALCON) -> List[int]:
    return [(x + y) % q for x, y in zip(a, b)]


def poly_mul_neg(a: Sequence[int], b: Sequence[int], q: int | None = None) -> List[int]:
    n = len(a)
    out = [0] * n
    for i, ai in enumerate(a):
        for j, bj in enumerate(b):
            idx = i + j
            if idx < n:
                out[idx] += ai * bj
            else:
                out[idx - n] -= ai * bj
    return [v % q for v in out] if q is not None else out


def negacyclic_matrix(poly: Sequence[int]) -> List[List[int]]:
    """Build d x d negacyclic matrix M(poly) where M(poly) * v = poly * v mod (X^d + 1)."""
    d = len(poly)
    mat = [[0] * d for _ in range(d)]
    for col in range(d):
        for row in range(d):
            if row >= col:
                mat[row][col] = poly[row - col]
            else:
                mat[row][col] = -poly[d + row - col]
    return mat


def mat_inv_mod(mat: Sequence[Sequence[int]], q: int) -> List[List[int]] | None:
    """Gauss-Jordan matrix inversion mod prime q."""
    n = len(mat)
    aug = [[mat[r][c] % q for c in range(n)] + [1 if r == c else 0 for c in range(n)] for r in range(n)]
    for col in range(n):
        piv = -1
        for r in range(col, n):
            if aug[r][col] % q != 0:
                piv = r
                break
        if piv == -1:
            return None
        aug[col], aug[piv] = aug[piv], aug[col]
        inv_p = pow(aug[col][col], q - 2, q)
        aug[col] = [(v * inv_p) % q for v in aug[col]]
        for r in range(n):
            if r != col and aug[r][col] != 0:
                factor = aug[r][col]
                aug[r] = [(aug[r][c] - factor * aug[col][c]) % q for c in range(2 * n)]
    return [row[n:] for row in aug]


def poly_inv_mod(poly: Sequence[int], q: int = Q_FALCON) -> List[int] | None:
    m = negacyclic_matrix(poly)
    inv_m = mat_inv_mod(m, q)
    if inv_m is None:
        return None
    return [inv_m[r][0] for r in range(len(poly))]


def _vec_dot(u: Sequence[float], v: Sequence[float]) -> float:
    return sum(a * b for a, b in zip(u, v))


def gram_schmidt(basis: Sequence[Sequence[float]]) -> Tuple[List[List[float]], List[float]]:
    """Return orthogonalized rows b_i* and squared norms ||b_i*||^2."""
    orth: List[List[float]] = []
    sq_norms: List[float] = []
    for row in basis:
        v = [float(x) for x in row]
        for o, sn in zip(orth, sq_norms):
            mu = _vec_dot(v, o) / sn
            v = [vi - mu * oi for vi, oi in zip(v, o)]
        orth.append(v)
        sq_norms.append(_vec_dot(v, v))
    return orth, sq_norms


def sample_discrete_gaussian_1d(center: float, sigma: float, rng: random.Random) -> int:
    """Exact rejection-sampled 1D discrete Gaussian D_{Z, sigma, center}."""
    bound = max(4, int(math.ceil(6.0 * sigma)))
    c_int = int(round(center))
    inv_2s2 = 1.0 / (2.0 * sigma * sigma)
    while True:
        z = c_int + rng.randint(-bound, bound)
        prob = math.exp(-((z - center) ** 2) * inv_2s2)
        if rng.random() <= prob:
            return z


@dataclass
class FalconKeyPair:
    f: List[int]
    g: List[int]
    F: List[int]
    G: List[int]
    h: List[int]
    basis: List[List[int]]  # 2d x 2d integer rows spanning the q-ary NTRU lattice
    gs_orth: List[List[float]]
    gs_sq_norms: List[float]


def build_ntru_trapdoor(seed: int = 42) -> FalconKeyPair:
    """Construct a valid NTRU trapdoor basis satisfying f*G - g*F = q over Z[X]/(X^4+1)."""
    # Choose short invertible f and g with f = [3, -1, 1, 0], g = [1, 2, -1, 1]
    # and solve exact integer linear system for (F, G) with f*G - g*F = q, then Babai-reduce (F, G).
    # For X^4 + 1, we use a well-conditioned short pair where f*G - g*F = Q_FALCON is solved exactly.
    f = [2, 1, 0, 0]  # norm = 2^4 + 1^4 = 17 (prime!)
    g = [1, 1, -1, 0]
    f_inv = poly_inv_mod(f, Q_FALCON)
    assert f_inv is not None
    h = poly_mul_neg(g, f_inv, Q_FALCON)

    mf = negacyclic_matrix(f)
    mg = negacyclic_matrix(g)

    def det3(m: List[List[int]]) -> int:
        return (
            m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
            - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
            + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
        )

    adj = [[0] * 4 for _ in range(4)]
    for r in range(4):
        for c in range(4):
            minor = [[mf[i][j] for j in range(4) if j != c] for i in range(4) if i != r]
            adj[c][r] = ((-1) ** (r + c)) * det3(minor)
    det_f = sum(mf[0][c] * adj[c][0] for c in range(4))
    assert det_f == 17

    # Since det_f = 17 is prime, invert M(g) directly mod 17 so q*e0 + g*F == 0 mod 17
    mg_inv_17 = mat_inv_mod(mg, 17)
    assert mg_inv_17 is not None
    F_cand = [((-mg_inv_17[r][0] * Q_FALCON) % 17) for r in range(4)]
    F_cand = [v - 17 if v > 8 else v for v in F_cand]
    # Compute G = M(f)^{-1} * (q*e0 + g*F)
    num = [Q_FALCON if r == 0 else 0 for r in range(4)]
    gF = poly_mul_neg(g, F_cand)
    rhs = [num[r] + gF[r] for r in range(4)]
    G_num = [sum(adj[r][c] * rhs[c] for c in range(4)) for r in range(4)]
    assert all(val % det_f == 0 for val in G_num)
    G_cand = [val // det_f for val in G_num]

    # Babai-reduce (F, G) against (f, g) to shorten trapdoor vectors
    # Subtract k*(f, g) so F, G are as short as possible
    def dot_fg(u: Sequence[int], v: Sequence[int]) -> int:
        return sum(a * b for a, b in zip(u, v))

    norm_fg = dot_fg(f, f) + dot_fg(g, g)
    k_red = int(round((dot_fg(F_cand, f) + dot_fg(G_cand, g)) / norm_fg))
    F_sol = [F_cand[i] - k_red * f[i] for i in range(4)]
    G_sol = [G_cand[i] - k_red * g[i] for i in range(4)]

    # Verify NTRU equation f*G - g*F == [Q_FALCON, 0, 0, 0]
    fG = poly_mul_neg(f, G_sol)
    gF2 = poly_mul_neg(g, F_sol)
    diff = [fG[i] - gF2[i] for i in range(4)]
    assert diff == [Q_FALCON, 0, 0, 0], f"NTRU equation failed: {diff}"

    # Build 8x8 trapdoor basis B (rows are lattice vectors (v1, v2) satisfying v1 + v2*h == 0 mod q)
    # Note: g + (-f)*h = g - f*(g*f^{-1}) = 0 mod q, and G + (-F)*h = (f*G - g*F)*f^{-1} = q*f^{-1} = 0 mod q!
    # Transpose negacyclic matrices so rows represent polynomial multiples
    mg_t = [[negacyclic_matrix(g)[c][r] for c in range(4)] for r in range(4)]
    mf_neg_t = [[-negacyclic_matrix(f)[c][r] for c in range(4)] for r in range(4)]
    mG_t = [[negacyclic_matrix(G_sol)[c][r] for c in range(4)] for r in range(4)]
    mF_neg_t = [[-negacyclic_matrix(F_sol)[c][r] for c in range(4)] for r in range(4)]

    basis: List[List[int]] = []
    for r in range(4):
        basis.append(mg_t[r] + mf_neg_t[r])
    for r in range(4):
        basis.append(mG_t[r] + mF_neg_t[r])

    # Verify every basis row satisfies v1 + v2*h == 0 mod Q_FALCON
    for row in basis:
        v1, v2 = row[:4], row[4:]
        chk = poly_add_q(v1, poly_mul_neg(v2, h, Q_FALCON), Q_FALCON)
        assert chk == [0, 0, 0, 0]

    gs_orth, gs_sq = gram_schmidt(basis)
    return FalconKeyPair(f=f, g=g, F=F_sol, G=G_sol, h=h, basis=basis, gs_orth=gs_orth, gs_sq_norms=gs_sq)


def hash_to_point(msg: bytes) -> List[int]:
    d = hashlib.sha256(msg).digest()
    return [int.from_bytes(d[2 * i : 2 * i + 2], "big") % Q_FALCON for i in range(DIM)]


def falcon_sign(
    kp: FalconKeyPair,
    msg: bytes,
    sigma: float,
    rng: random.Random,
    use_gaussian: bool = True,
) -> Tuple[List[int], List[int]]:
    """Sign message via GPV/Klein discrete Gaussian sampling (or deterministic Babai rounding).

    Target vector t = (c, 0) in Z^{2d}. Sample lattice vector v in Lambda(B) close to t,
    then signature s = t - v = (s1, s2) satisfies s1 + s2*h == c mod q.
    """
    c = hash_to_point(msg)
    target = [float(x) for x in c] + [0.0] * DIM
    rem = list(target)
    v = [0] * (2 * DIM)

    for i in range(2 * DIM - 1, -1, -1):
        center = _vec_dot(rem, kp.gs_orth[i]) / kp.gs_sq_norms[i]
        if use_gaussian:
            sigma_i = sigma / math.sqrt(kp.gs_sq_norms[i])
            zi = sample_discrete_gaussian_1d(center, sigma_i, rng)
        else:
            zi = int(round(center))
        for j in range(2 * DIM):
            rem[j] -= zi * kp.basis[i][j]
            v[j] += zi * kp.basis[i][j]

    s1 = [int(target[j]) - v[j] for j in range(DIM)]
    s2 = [int(target[DIM + j]) - v[DIM + j] for j in range(DIM)]
    return s1, s2


def falcon_verify(kp: FalconKeyPair, msg: bytes, s1: Sequence[int], s2: Sequence[int], norm_bound: float) -> bool:
    c = hash_to_point(msg)
    chk = poly_add_q(s1, poly_mul_neg(s2, kp.h, Q_FALCON), Q_FALCON)
    if chk != c:
        return False
    norm = math.sqrt(sum(x * x for x in s1) + sum(x * x for x in s2))
    return norm <= norm_bound


def measure_anisotropy(samples: Sequence[Sequence[int]], gs_orth: Sequence[Sequence[float]]) -> float:
    """Measure ratio of max/min projected variance along Gram-Schmidt basis directions.

    For an ideal spherical Gaussian (GPV/Klein), variance along every unit direction is
    equal (anisotropy ~ 1.0), revealing ZERO information about the secret trapdoor basis.
    For Babai rounding, variance along direction b_i* scales as ||b_i*||^2 / 12, leaking B!
    """
    variances: List[float] = []
    for o in gs_orth:
        norm_o = math.sqrt(_vec_dot(o, o))
        unit = [x / norm_o for x in o]
        projs = [_vec_dot(s, unit) for s in samples]
        mean = sum(projs) / len(projs)
        var = sum((p - mean) ** 2 for p in projs) / len(projs)
        variances.append(var)
    return max(variances) / max(min(variances), 1e-9)


def run_benchmarks() -> Dict[str, object]:
    kp = build_ntru_trapdoor(seed=42)
    max_gs_norm = math.sqrt(max(kp.gs_sq_norms))
    min_gs_norm = math.sqrt(min(kp.gs_sq_norms))

    # 1. Sweep Gaussian width sigma (multiples of max ||b_i*||)
    sigma_rows: List[Dict[str, object]] = []
    for mult in (1.2, 1.5, 2.0, 2.5):
        sigma = mult * max_gs_norm
        rng = random.Random(int(mult * 100))
        sigs: List[List[int]] = []
        norms: List[float] = []
        bound = sigma * math.sqrt(2 * DIM) * 2.5
        for i in range(120):
            msg = f"falcon-sig-{mult}-{i}".encode()
            s1, s2 = falcon_sign(kp, msg, sigma, rng, use_gaussian=True)
            assert falcon_verify(kp, msg, s1, s2, norm_bound=bound)
            vec = s1 + s2
            sigs.append(vec)
            norms.append(math.sqrt(sum(x * x for x in vec)))
        aniso = measure_anisotropy(sigs, kp.gs_orth)
        sigma_rows.append(
            {
                "sigma_mult": mult,
                "sigma": round(sigma, 1),
                "avg_sig_norm": round(sum(norms) / len(norms), 1),
                "anisotropy_ratio": round(aniso, 2),
            }
        )

    # 2. Compare GPV/Klein Gaussian (sigma = 1.5*max_gs) vs. Deterministic Babai Rounding
    rng_b = random.Random(999)
    babai_sigs: List[List[int]] = []
    babai_norms: List[float] = []
    for i in range(120):
        msg = f"babai-sig-{i}".encode()
        s1, s2 = falcon_sign(kp, msg, sigma=1.5 * max_gs_norm, rng=rng_b, use_gaussian=False)
        assert falcon_verify(kp, msg, s1, s2, norm_bound=1e9)
        vec = s1 + s2
        babai_sigs.append(vec)
        babai_norms.append(math.sqrt(sum(x * x for x in vec)))
    babai_aniso = measure_anisotropy(babai_sigs, kp.gs_orth)

    return {
        "q": Q_FALCON,
        "dim": 2 * DIM,
        "min_gs_norm": round(min_gs_norm, 2),
        "max_gs_norm": round(max_gs_norm, 2),
        "sigma_rows": sigma_rows,
        "babai_avg_norm": round(sum(babai_norms) / len(babai_norms), 1),
        "babai_anisotropy_ratio": round(babai_aniso, 2),
    }


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    bar_chart(
        title="Secret Trapdoor Leakage: Variance Anisotropy (Max/Min Direction)",
        subtitle="1.0 = ideal spherical Gaussian (zero leakage); high ratio leaks secret NTRU basis",
        labels=["Babai Rounding (Leaks B)"] + [f"GPV {r['sigma_mult']}x GS" for r in res["sigma_rows"]],
        values=[res["babai_anisotropy_ratio"]] + [r["anisotropy_ratio"] for r in res["sigma_rows"]],
        y_label="Max / Min Directional Variance Ratio",
        out_path=out_dir / "falcon_anisotropy_leakage.svg",
    )

    bar_chart(
        title="FALCON Signature Euclidean Norm ||s||_2 vs. Gaussian Width",
        subtitle="Tradeoff between signature compactness and trapdoor hiding across sigma",
        labels=["Babai (Unsafe)"] + [f"GPV {r['sigma_mult']}x GS" for r in res["sigma_rows"]],
        values=[res["babai_avg_norm"]] + [r["avg_sig_norm"] for r in res["sigma_rows"]],
        y_label="Average Signature Norm ||s||_2",
        out_path=out_dir / "falcon_signature_norms.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
