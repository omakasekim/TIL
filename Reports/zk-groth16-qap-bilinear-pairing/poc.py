#!/usr/bin/env python3
"""Groth16 zk-SNARK: R1CS -> QAP -> Bilinear Pairing Verification (Pure Python).

Implements from scratch using only Python's standard library:
1. Rank-1 Constraint System (R1CS) construction for arithmetic circuits
   (f(x) = x^3 + x + 5 and parameterized multi-constraint cubic chains).
2. Quadratic Arithmetic Program (QAP) compilation via Lagrange interpolation
   over F_r and polynomial division H(x) = (A(x)B(x) - C(x)) / Z(x).
3. Supersingular Elliptic Curve E(F_p): y^2 = x^3 + x (p = 3 mod 4, r | p + 1)
   with extension field F_{p^2} = F_p[i]/(i^2 + 1), distortion map phi(x,y) = (-x, i*y),
   and Miller's algorithm + final exponentiation for the Tate bilinear pairing.
4. Full Groth16 Trusted Setup, Randomized Proof Generation (A, B, C),
   and Constant-Time 3-Pairing Verification + Soundness (tamper rejection).
"""

from __future__ import annotations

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

from scripts.svg_charts import bar_chart, line_chart

# Supersingular pairing-friendly parameters:
# r = 1009 is the prime subgroup order, p = 12 * r - 1 = 12107 is prime with p = 3 mod 4.
R_ORDER = 1009
P_FIELD = 12107


# --- Finite Field F_p and Extension Field F_{p^2} = F_p[i]/(i^2 + 1) ---


@dataclass(frozen=True)
class Fp2:
    c0: int
    c1: int

    def __add__(self, o: Fp2) -> Fp2:
        return Fp2((self.c0 + o.c0) % P_FIELD, (self.c1 + o.c1) % P_FIELD)

    def __sub__(self, o: Fp2) -> Fp2:
        return Fp2((self.c0 - o.c0) % P_FIELD, (self.c1 - o.c1) % P_FIELD)

    def __mul__(self, o: Fp2) -> Fp2:
        a, b = self.c0, self.c1
        c, d = o.c0, o.c1
        return Fp2((a * c - b * d) % P_FIELD, (a * d + b * c) % P_FIELD)

    def __neg__(self) -> Fp2:
        return Fp2((-self.c0) % P_FIELD, (-self.c1) % P_FIELD)

    def inv(self) -> Fp2:
        norm = (self.c0 * self.c0 + self.c1 * self.c1) % P_FIELD
        inv_norm = pow(norm, P_FIELD - 2, P_FIELD)
        return Fp2((self.c0 * inv_norm) % P_FIELD, (-self.c1 * inv_norm) % P_FIELD)

    def __truediv__(self, o: Fp2) -> Fp2:
        return self * o.inv()

    def __pow__(self, exp: int) -> Fp2:
        res = Fp2(1, 0)
        base = self
        e = exp
        while e > 0:
            if e & 1:
                res = res * base
            base = base * base
            e >>= 1
        return res


# --- Elliptic Curve E(F_{p^2}): y^2 = x^3 + x ---

Point = Optional[Tuple[Fp2, Fp2]]


def ec_add(P: Point, Q: Point) -> Point:
    if P is None:
        return Q
    if Q is None:
        return P
    x1, y1 = P
    x2, y2 = Q
    if x1 == x2:
        if (y1 + y2) == Fp2(0, 0):
            return None
        num = Fp2(3, 0) * x1 * x1 + Fp2(1, 0)
        den = Fp2(2, 0) * y1
        lam = num / den
    else:
        lam = (y2 - y1) / (x2 - x1)
    x3 = lam * lam - x1 - x2
    y3 = lam * (x1 - x3) - y1
    return (x3, y3)


def ec_neg(P: Point) -> Point:
    if P is None:
        return None
    return (P[0], -P[1])


def ec_mul(k: int, P: Point) -> Point:
    k %= R_ORDER
    if k == 0 or P is None:
        return None
    res: Point = None
    addend: Point = P
    while k > 0:
        if k & 1:
            res = ec_add(res, addend)
        addend = ec_add(addend, addend)
        k >>= 1
    return res


def distortion_map(P: Point) -> Point:
    """Distortion map phi(x, y) = (-x, i*y) mapping E(F_p)[r] -> E(F_{p^2})[r] \\ E(F_p)."""
    if P is None:
        return None
    return (-P[0], Fp2(0, 1) * P[1])


def _find_generator() -> Point:
    cofactor = (P_FIELD + 1) // R_ORDER
    for x in range(1, P_FIELD):
        rhs = (x * x * x + x) % P_FIELD
        if pow(rhs, (P_FIELD - 1) // 2, P_FIELD) == 1:
            y = pow(rhs, (P_FIELD + 1) // 4, P_FIELD)
            base: Point = (Fp2(x, 0), Fp2(y, 0))
            # Multiply by cofactor to land in r-torsion subgroup
            res: Point = None
            addend: Point = base
            c = cofactor
            while c > 0:
                if c & 1:
                    res = ec_add(res, addend)
                addend = ec_add(addend, addend)
                c >>= 1
            if res is not None:
                return res
    raise RuntimeError("No generator found")


G1 = _find_generator()
G2 = distortion_map(G1)


def _line_eval(P: Point, Q: Point, R: Point) -> Fp2:
    """Evaluate line through P and Q at point R (with P, Q != None, R != None)."""
    assert P is not None and Q is not None and R is not None
    x1, y1 = P
    x2, y2 = Q
    xr, yr = R
    if x1 == x2 and y1 == -y2:
        return xr - x1
    if x1 == x2 and y1 == y2:
        lam = (Fp2(3, 0) * x1 * x1 + Fp2(1, 0)) / (Fp2(2, 0) * y1)
    else:
        lam = (y2 - y1) / (x2 - x1)
    return (yr - y1) - lam * (xr - x1)


def _vertical_eval(P: Point, R: Point) -> Fp2:
    assert P is not None and R is not None
    return R[0] - P[0]


def tate_pairing(P: Point, Q: Point) -> Fp2:
    """Modified Tate pairing e(P, Q) -> F_{p^2}^* of order r via Miller's algorithm."""
    if P is None or Q is None:
        return Fp2(1, 0)
    f = Fp2(1, 0)
    T = P
    bits = bin(R_ORDER)[3:]  # skip '0b1'
    for bit in bits:
        l_tt = _line_eval(T, T, Q)
        T2 = ec_add(T, T)
        v_2t = Fp2(1, 0) if T2 is None else _vertical_eval(T2, Q)
        f = f * f * (l_tt / v_2t)
        T = T2
        if bit == "1":
            l_tp = _line_eval(T, P, Q)
            TP = ec_add(T, P)
            v_tp = Fp2(1, 0) if TP is None else _vertical_eval(TP, Q)
            f = f * (l_tp / v_tp)
            T = TP
    final_exp = (P_FIELD * P_FIELD - 1) // R_ORDER
    return f ** final_exp


# --- Polynomial Arithmetic over F_r ---


def poly_trim(p: List[int]) -> List[int]:
    out = [c % R_ORDER for c in p]
    while len(out) > 1 and out[-1] == 0:
        out.pop()
    return out


def poly_add(a: List[int], b: List[int]) -> List[int]:
    n = max(len(a), len(b))
    res = [0] * n
    for i in range(n):
        va = a[i] if i < len(a) else 0
        vb = b[i] if i < len(b) else 0
        res[i] = (va + vb) % R_ORDER
    return poly_trim(res)


def poly_sub(a: List[int], b: List[int]) -> List[int]:
    n = max(len(a), len(b))
    res = [0] * n
    for i in range(n):
        va = a[i] if i < len(a) else 0
        vb = b[i] if i < len(b) else 0
        res[i] = (va - vb) % R_ORDER
    return poly_trim(res)


def poly_mul(a: List[int], b: List[int]) -> List[int]:
    res = [0] * (len(a) + len(b) - 1)
    for i, ca in enumerate(a):
        if ca == 0:
            continue
        for j, cb in enumerate(b):
            res[i + j] = (res[i + j] + ca * cb) % R_ORDER
    return poly_trim(res)


def poly_scale(a: List[int], s: int) -> List[int]:
    s %= R_ORDER
    return poly_trim([(c * s) % R_ORDER for c in a])


def poly_eval(p: List[int], x: int) -> int:
    acc = 0
    for c in reversed(p):
        acc = (acc * x + c) % R_ORDER
    return acc


def poly_divmod(num: List[int], den: List[int]) -> Tuple[List[int], List[int]]:
    num = poly_trim(num)
    den = poly_trim(den)
    if den == [0]:
        raise ZeroDivisionError("Polynomial division by zero")
    deg_d = len(den) - 1
    inv_lead = pow(den[-1], R_ORDER - 2, R_ORDER)
    rem = list(num)
    quot = [0] * max(1, len(num) - len(den) + 1)
    while len(rem) - 1 >= deg_d and not (len(rem) == 1 and rem[0] == 0):
        shift = len(rem) - 1 - deg_d
        coef = (rem[-1] * inv_lead) % R_ORDER
        quot[shift] = coef
        for i in range(len(den)):
            rem[shift + i] = (rem[shift + i] - coef * den[i]) % R_ORDER
        rem = poly_trim(rem)
    return poly_trim(quot), rem


def lagrange_interpolate(xs: List[int], ys: List[int]) -> List[int]:
    res = [0]
    n = len(xs)
    for i in range(n):
        if ys[i] % R_ORDER == 0:
            continue
        basis = [1]
        denom = 1
        for j in range(n):
            if i == j:
                continue
            basis = poly_mul(basis, [(-xs[j]) % R_ORDER, 1])
            denom = (denom * (xs[i] - xs[j])) % R_ORDER
        factor = (ys[i] * pow(denom, R_ORDER - 2, R_ORDER)) % R_ORDER
        res = poly_add(res, poly_scale(basis, factor))
    return res


# --- R1CS & QAP Construction ---


@dataclass
class R1CS:
    num_vars: int
    num_public: int  # indices 0..num_public are public (0 is constant 1)
    A: List[List[int]]
    B: List[List[int]]
    C: List[List[int]]


@dataclass
class QAP:
    num_vars: int
    num_public: int
    num_constraints: int
    U: List[List[int]]  # U_i(x) for each wire i
    V: List[List[int]]
    W: List[List[int]]
    Z: List[int]        # Vanishing polynomial prod_{k=1}^m (x - k)


def build_cubic_chain_r1cs(num_constraints: int, x_val: int) -> Tuple[R1CS, List[int]]:
    """Build an R1CS with `num_constraints` >= 4 encoding:
      s1 = x * x
      s2 = s1 * x
      s3 = (s2 + x) * 1
      y  = (s3 + 5) * 1
      plus chained squaring/addition gates to reach `num_constraints`.
    Public wires: [1, y_final]. Private wires: [x, intermediates...].
    """
    assert num_constraints >= 4
    # Wire layout: 0 -> const 1, 1 -> final output (public), 2 -> x (private), 3.. -> intermediates
    num_vars = num_constraints + 2
    w = [0] * num_vars
    w[0] = 1
    w[2] = x_val % R_ORDER

    A: List[List[int]] = []
    B: List[List[int]] = []
    C: List[List[int]] = []

    def add_gate(a_terms: Dict[int, int], b_terms: Dict[int, int], c_idx: int, c_val: int) -> None:
        ra = [0] * num_vars
        rb = [0] * num_vars
        rc = [0] * num_vars
        for k, v in a_terms.items():
            ra[k] = v % R_ORDER
        for k, v in b_terms.items():
            rb[k] = v % R_ORDER
        rc[c_idx] = 1
        w[c_idx] = c_val % R_ORDER
        A.append(ra)
        B.append(rb)
        C.append(rc)

    # Gate 0: s1 = x * x -> wire 3
    s1 = (w[2] * w[2]) % R_ORDER
    add_gate({2: 1}, {2: 1}, 3, s1)
    # Gate 1: s2 = s1 * x -> wire 4
    s2 = (s1 * w[2]) % R_ORDER
    add_gate({3: 1}, {2: 1}, 4, s2)
    # Gate 2: s3 = (s2 + x) * 1 -> wire 5
    s3 = (s2 + w[2]) % R_ORDER
    add_gate({4: 1, 2: 1}, {0: 1}, 5, s3)

    prev_idx = 5
    prev_val = s3
    # Extra intermediate gates if num_constraints > 4
    for g in range(3, num_constraints - 1):
        nxt_idx = g + 3
        nxt_val = (prev_val * w[2] + 3) % R_ORDER
        # Represent (prev_val * x) = nxt_val - 3 => prev_val * x = nxt - 3*1
        # Keep simple multiplicative gate: nxt = (prev + 1) * (x + g)
        nxt_val = ((prev_val + 1) * (w[2] + g)) % R_ORDER
        add_gate({prev_idx: 1, 0: 1}, {2: 1, 0: g}, nxt_idx, nxt_val)
        prev_idx = nxt_idx
        prev_val = nxt_val

    # Final gate: wire 1 (public output) = (prev + 5) * 1
    out_val = (prev_val + 5) % R_ORDER
    add_gate({prev_idx: 1, 0: 5}, {0: 1}, 1, out_val)

    return R1CS(num_vars=num_vars, num_public=2, A=A, B=B, C=C), w


def r1cs_to_qap(r1cs: R1CS) -> QAP:
    m = len(r1cs.A)
    xs = list(range(1, m + 1))
    U = [lagrange_interpolate(xs, [r1cs.A[k][i] for k in range(m)]) for i in range(r1cs.num_vars)]
    V = [lagrange_interpolate(xs, [r1cs.B[k][i] for k in range(m)]) for i in range(r1cs.num_vars)]
    W = [lagrange_interpolate(xs, [r1cs.C[k][i] for k in range(m)]) for i in range(r1cs.num_vars)]
    Z = [1]
    for xk in xs:
        Z = poly_mul(Z, [(-xk) % R_ORDER, 1])
    return QAP(
        num_vars=r1cs.num_vars,
        num_public=r1cs.num_public,
        num_constraints=m,
        U=U,
        V=V,
        W=W,
        Z=Z,
    )


# --- Groth16 Setup, Prove, Verify ---


@dataclass
class ProvingKey:
    alpha_g1: Point
    beta_g1: Point
    beta_g2: Point
    delta_g1: Point
    delta_g2: Point
    u_g1: List[Point]
    v_g1: List[Point]
    v_g2: List[Point]
    l_g1: List[Point]   # private wire linear combination / delta
    h_g1: List[Point]   # tau^j * Z(tau) / delta in G1


@dataclass
class VerifyingKey:
    alpha_beta_gt: Fp2
    gamma_g2: Point
    delta_g2: Point
    ic_g1: List[Point]  # public wire commitment / gamma


@dataclass
class Groth16Proof:
    A: Point
    B: Point
    C: Point


def groth16_setup(qap: QAP, rng: random.Random) -> Tuple[ProvingKey, VerifyingKey]:
    # Toxic waste: tau not in {1..m}, alpha, beta, gamma, delta != 0
    tau = rng.randrange(qap.num_constraints + 2, R_ORDER)
    alpha = rng.randrange(1, R_ORDER)
    beta = rng.randrange(1, R_ORDER)
    gamma = rng.randrange(1, R_ORDER)
    delta = rng.randrange(1, R_ORDER)

    inv_gamma = pow(gamma, R_ORDER - 2, R_ORDER)
    inv_delta = pow(delta, R_ORDER - 2, R_ORDER)

    alpha_g1 = ec_mul(alpha, G1)
    beta_g1 = ec_mul(beta, G1)
    beta_g2 = ec_mul(beta, G2)
    gamma_g2 = ec_mul(gamma, G2)
    delta_g1 = ec_mul(delta, G1)
    delta_g2 = ec_mul(delta, G2)

    u_vals = [poly_eval(p, tau) for p in qap.U]
    v_vals = [poly_eval(p, tau) for p in qap.V]
    w_vals = [poly_eval(p, tau) for p in qap.W]

    u_g1 = [ec_mul(u, G1) for u in u_vals]
    v_g1 = [ec_mul(v, G1) for v in v_vals]
    v_g2 = [ec_mul(v, G2) for v in v_vals]

    ic_g1: List[Point] = []
    for i in range(qap.num_public):
        num = (beta * u_vals[i] + alpha * v_vals[i] + w_vals[i]) % R_ORDER
        ic_g1.append(ec_mul((num * inv_gamma) % R_ORDER, G1))

    l_g1: List[Point] = []
    for i in range(qap.num_public, qap.num_vars):
        num = (beta * u_vals[i] + alpha * v_vals[i] + w_vals[i]) % R_ORDER
        l_g1.append(ec_mul((num * inv_delta) % R_ORDER, G1))

    z_tau = poly_eval(qap.Z, tau)
    h_g1: List[Point] = []
    tau_pow = 1
    for _ in range(qap.num_constraints):
        coeff = (tau_pow * z_tau * inv_delta) % R_ORDER
        h_g1.append(ec_mul(coeff, G1))
        tau_pow = (tau_pow * tau) % R_ORDER

    alpha_beta_gt = tate_pairing(alpha_g1, beta_g2)
    pk = ProvingKey(alpha_g1, beta_g1, beta_g2, delta_g1, delta_g2, u_g1, v_g1, v_g2, l_g1, h_g1)
    vk = VerifyingKey(alpha_beta_gt, gamma_g2, delta_g2, ic_g1)
    return pk, vk


def _msm(scalars: List[int], points: List[Point]) -> Point:
    acc: Point = None
    for s, pt in zip(scalars, points):
        if s % R_ORDER != 0 and pt is not None:
            acc = ec_add(acc, ec_mul(s, pt))
    return acc


def groth16_prove(qap: QAP, pk: ProvingKey, witness: List[int], rng: random.Random) -> Groth16Proof:
    # Compute A(x), B(x), C(x) and quotient H(x) = (A(x)B(x) - C(x)) / Z(x)
    A_poly = [0]
    B_poly = [0]
    C_poly = [0]
    for i, wi in enumerate(witness):
        if wi % R_ORDER == 0:
            continue
        A_poly = poly_add(A_poly, poly_scale(qap.U[i], wi))
        B_poly = poly_add(B_poly, poly_scale(qap.V[i], wi))
        C_poly = poly_add(C_poly, poly_scale(qap.W[i], wi))

    P_poly = poly_sub(poly_mul(A_poly, B_poly), C_poly)
    H_poly, rem = poly_divmod(P_poly, qap.Z)
    if rem != [0]:
        raise ValueError("Witness does not satisfy R1CS/QAP divisibility")

    r_blind = rng.randrange(1, R_ORDER)
    s_blind = rng.randrange(1, R_ORDER)

    # [A]_1 = [alpha]_1 + sum w_i [u_i(tau)]_1 + r [delta]_1
    A_pt = ec_add(pk.alpha_g1, _msm(witness, pk.u_g1))
    A_pt = ec_add(A_pt, ec_mul(r_blind, pk.delta_g1))

    # [B]_2 = [beta]_2 + sum w_i [v_i(tau)]_2 + s [delta]_2
    B_pt2 = ec_add(pk.beta_g2, _msm(witness, pk.v_g2))
    B_pt2 = ec_add(B_pt2, ec_mul(s_blind, pk.delta_g2))

    # [B]_1 = [beta]_1 + sum w_i [v_i(tau)]_1 + s [delta]_1
    B_pt1 = ec_add(pk.beta_g1, _msm(witness, pk.v_g1))
    B_pt1 = ec_add(B_pt1, ec_mul(s_blind, pk.delta_g1))

    # [C]_1 = sum_{priv} w_i [L_i]_1 + sum H_j [tau^j Z(tau)/delta]_1 + s[A]_1 + r[B]_1 - r*s[delta]_1
    priv_w = witness[qap.num_public:]
    C_pt = _msm(priv_w, pk.l_g1)
    C_pt = ec_add(C_pt, _msm(H_poly, pk.h_g1[: len(H_poly)]))
    C_pt = ec_add(C_pt, ec_mul(s_blind, A_pt))
    C_pt = ec_add(C_pt, ec_mul(r_blind, B_pt1))
    rs_delta = ec_mul((r_blind * s_blind) % R_ORDER, pk.delta_g1)
    C_pt = ec_add(C_pt, ec_neg(rs_delta))

    return Groth16Proof(A=A_pt, B=B_pt2, C=C_pt)


def groth16_verify(vk: VerifyingKey, public_inputs: List[int], proof: Groth16Proof) -> bool:
    """Check e(A, B) = e(alpha, beta) * e(IC, gamma) * e(C, delta) for canonical public inputs.

    Wire 0 is the constant 1. With any other value, or with values that are only equal
    modulo r, one proof would also verify for statements that were never proved.
    """
    if len(public_inputs) != len(vk.ic_g1) or public_inputs[0] != 1:
        return False
    if any(not 0 <= v < R_ORDER for v in public_inputs):
        return False
    ic_acc = _msm(public_inputs, vk.ic_g1)
    lhs = tate_pairing(proof.A, proof.B)
    rhs = (
        vk.alpha_beta_gt
        * tate_pairing(ic_acc, vk.gamma_g2)
        * tate_pairing(proof.C, vk.delta_g2)
    )
    return lhs == rhs


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    constraint_counts = [4, 8, 12, 16]
    rows: List[Dict[str, object]] = []

    for m in constraint_counts:
        r1cs, witness = build_cubic_chain_r1cs(m, x_val=3)
        qap = r1cs_to_qap(r1cs)

        t0 = time.perf_counter()
        pk, vk = groth16_setup(qap, rng)
        t_setup_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        proof = groth16_prove(qap, pk, witness, rng)
        t_prove_ms = (time.perf_counter() - t0) * 1000.0

        pub = witness[: qap.num_public]
        t0 = time.perf_counter()
        valid = groth16_verify(vk, pub, proof)
        t_verify_ms = (time.perf_counter() - t0) * 1000.0

        # Soundness check: tamper with public output and with proof C
        tampered_pub = [pub[0], (pub[1] + 1) % R_ORDER]
        bad_pub_ok = groth16_verify(vk, tampered_pub, proof)
        forged_proof = Groth16Proof(proof.A, proof.B, ec_add(proof.C, G1))
        bad_proof_ok = groth16_verify(vk, pub, forged_proof)

        assert valid and not bad_pub_ok and not bad_proof_ok

        rows.append(
            {
                "constraints": m,
                "wires": r1cs.num_vars,
                "setup_ms": round(t_setup_ms, 2),
                "prove_ms": round(t_prove_ms, 2),
                "verify_ms": round(t_verify_ms, 2),
                "proof_group_elements": 3,
                "pairings_in_verify": 3,
                "valid": valid,
                "tamper_rejected": (not bad_pub_ok) and (not bad_proof_ok),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    x_labels = [f"m={r['constraints']}" for r in rows]
    line_chart(
        title="Groth16 Prover vs. Constant-Time Verifier Latency",
        subtitle=f"Supersingular Tate Pairing over E(F_{P_FIELD}), subgroup r={R_ORDER}",
        x_labels=x_labels,
        series=[
            ("Prove (ms)", [float(r["prove_ms"]) for r in rows]),
            ("Verify (ms, 3 pairings)", [float(r["verify_ms"]) for r in rows]),
        ],
        y_label="Latency (ms)",
        out_path=charts_dir / "groth16_prover_vs_verifier.svg",
    )

    last = rows[-1]
    bar_chart(
        title=f"Groth16 Phase Breakdown (m={last['constraints']} R1CS Constraints)",
        subtitle="Trusted Setup vs. Witness Proof Generation vs. Succinct Pairing Verification",
        labels=["Trusted Setup", "Prover (QAP+MSM)", "Verifier (3 Pairings)"],
        values=[float(last["setup_ms"]), float(last["prove_ms"]), float(last["verify_ms"])],
        y_label="Time (ms)",
        out_path=charts_dir / "groth16_phase_breakdown.svg",
    )

    return {"field_p": P_FIELD, "subgroup_r": R_ORDER, "benchmarks": rows}


if __name__ == "__main__":
    summary = run_benchmarks()
    print(json.dumps(summary, indent=2))
