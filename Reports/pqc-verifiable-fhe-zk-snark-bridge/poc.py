#!/usr/bin/env python3
"""Verifiable FHE (vFHE): Ring-to-Field ZK-SNARK Bridge Simulator.

Implements:
1. RLWE ciphertext encryption and homomorphic affine evaluation
   c_out = w * c_in + b over R_q = Z_q[X]/(X^d + 1), each with a bridge proof.
2. Naive in-circuit verification cost model (performing O(d^2) schoolbook polynomial
   multiplications inside a SNARK circuit) vs.
3. vFHE Schwartz-Zippel Ring-to-Field Bridge: lifts ring equation
   c_1(X) - a(X)*s(X) - e(X) - Delta*m(X) = k(X)*(X^d + 1) + q*r(X)
   to integers and checks it at a Fiat-Shamir random evaluation point
   alpha in F_p (p >> d*q^2), collapsing O(d^2) polynomial multiplication
   constraints into O(d) Horner evaluations and a single scalar identity check,
   plus explicit range checks on every witness polynomial.

No SNARK is produced. The proof carries the witness, and the verifier runs the checks that
the circuit would enforce (commitments, ranges, evaluations, identity). This shows that the
statement is sound, but the proof is neither zero-knowledge nor succinct.
"""

from __future__ import annotations

import hashlib
import json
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

MOD_Q = 12289
PLAIN_T = 16
DELTA = MOD_Q // PLAIN_T
# SNARK scalar field prime p = 2^61 - 1
SNARK_P = (1 << 61) - 1


def poly_mul_exact(a: Sequence[int], b: Sequence[int]) -> List[int]:
    """Exact polynomial multiplication over Z[X] (degree <= 2d - 2)."""
    out = [0] * (len(a) + len(b) - 1)
    for i, ai in enumerate(a):
        if ai == 0:
            continue
        for j, bj in enumerate(b):
            out[i + j] += ai * bj
    return out


def poly_divmod_cyclotomic(poly: Sequence[int], d: int) -> Tuple[List[int], List[int]]:
    """Exact Euclidean division of poly(X) by (X^d + 1) over Z[X]:
    poly(X) = k(X) * (X^d + 1) + rem(X), deg(rem) < d.
    """
    rem = list(poly)
    if len(rem) <= d:
        rem.extend([0] * (d - len(rem)))
        return [0] * d, rem
    quot = [0] * (len(rem) - d)
    for i in range(len(rem) - 1, d - 1, -1):
        coeff = rem[i]
        quot[i - d] = coeff
        rem[i] = 0
        rem[i - d] -= coeff
    return quot, rem[:d]


def eval_horner_mod_p(coeffs: Sequence[int], alpha: int, p: int = SNARK_P) -> int:
    acc = 0
    for c in reversed(coeffs):
        acc = (acc * alpha + c) % p
    return acc


def fs_challenge_p(tag: str) -> int:
    digest = hashlib.sha256(tag.encode()).digest()
    val = int.from_bytes(digest[:8], "big") % SNARK_P
    return val if val > 1 else 2


def commit_poly(label: str, poly: Sequence[int]) -> str:
    h = hashlib.sha256(label.encode())
    for c in poly:
        h.update(int(c).to_bytes(8, "big", signed=True))
    return h.hexdigest()


@dataclass
class VFHEProof:
    d: int
    alpha: int
    commits: Dict[str, str]
    evals: Dict[str, int]
    witness: Dict[str, List[int]]  # s, e, m, k, r: private inside a real SNARK
    constraints_bridge: int
    constraints_naive_schoolbook: int


def prove_vfhe_encryption(
    a_poly: Sequence[int],
    s_poly: Sequence[int],
    e_poly: Sequence[int],
    m_poly: Sequence[int],
) -> Tuple[List[int], VFHEProof]:
    """Encrypt RLWE ciphertext c1 = (a*s + e + Delta*m) mod (X^d+1, q)
    and produce a Schwartz-Zippel ring-to-field bridge proof.
    """
    d = len(a_poly)
    # 1. Exact product a(X)*s(X) over Z[X] = k(X)*(X^d + 1) + prod_mod_xd(X)
    exact_as = poly_mul_exact(a_poly, s_poly)
    k_poly, as_mod_xd = poly_divmod_cyclotomic(exact_as, d)

    # 2. Compute exact integer sum and quotient r(X) mod q:
    # as_mod_xd + e + Delta*m = c1 + q * r(X)
    c1: List[int] = []
    r_poly: List[int] = []
    for i in range(d):
        total = as_mod_xd[i] + e_poly[i] + DELTA * m_poly[i]
        ci = total % MOD_Q
        ri = (total - ci) // MOD_Q
        c1.append(ci)
        r_poly.append(ri)

    # 3. Commit to witness polynomials (s, e, m, k, r) and public (a, c1)
    commits = {
        "a": commit_poly("a", a_poly),
        "c1": commit_poly("c1", c1),
        "s": commit_poly("s", s_poly),
        "e": commit_poly("e", e_poly),
        "m": commit_poly("m", m_poly),
        "k": commit_poly("k", k_poly),
        "r": commit_poly("r", r_poly),
    }

    # 4. Fiat-Shamir challenge alpha in F_p
    alpha = fs_challenge_p("vfhe:" + ":".join(f"{k}={v}" for k, v in sorted(commits.items())))

    # 5. Evaluate all polynomials at alpha in F_p
    evals = {
        "a": eval_horner_mod_p(a_poly, alpha),
        "c1": eval_horner_mod_p(c1, alpha),
        "s": eval_horner_mod_p(s_poly, alpha),
        "e": eval_horner_mod_p(e_poly, alpha),
        "m": eval_horner_mod_p(m_poly, alpha),
        "k": eval_horner_mod_p(k_poly, alpha),
        "r": eval_horner_mod_p(r_poly, alpha),
    }

    # R1CS constraint estimates:
    # Bridge: O(d) Horner + range checks (~5*d constraints)
    # Naive schoolbook in-circuit: d^2 multiplications + modular reductions (~2*d^2 constraints)
    proof = VFHEProof(
        d=d,
        alpha=alpha,
        commits=commits,
        evals=evals,
        witness={"s": list(s_poly), "e": list(e_poly), "m": list(m_poly), "k": k_poly, "r": r_poly},
        constraints_bridge=5 * d + 4,
        constraints_naive_schoolbook=2 * d * d,
    )
    return c1, proof


def verify_vfhe_proof(
    proof: VFHEProof,
    a_poly: Sequence[int],
    c1_poly: Sequence[int],
    err_bound: int = 4,
    secret_bound: int = 1,
) -> bool:
    """Check c1 = a*s + e + Delta*m in R_q with ||s|| <= secret_bound, ||e|| <= err_bound, m in Z_t.

    The bounds are the verifier's own. Without the commitment and range checks a prover could
    pick evaluations that satisfy the scalar identity for any c1.
    """
    d = proof.d
    wit = proof.witness
    if len(a_poly) != d or len(c1_poly) != d or not all(0 <= c < MOD_Q for c in c1_poly):
        return False
    if set(wit) != {"s", "e", "m", "k", "r"} or any(len(poly) > d for poly in wit.values()):
        return False

    # Range checks. The bound on k and r keeps both sides of the integer identity far below p.
    quotient_bound = 2 * d * MOD_Q * secret_bound
    if not (
        all(abs(x) <= secret_bound for x in wit["s"])
        and all(abs(x) <= err_bound for x in wit["e"])
        and all(0 <= x < PLAIN_T for x in wit["m"])
        and all(abs(x) <= quotient_bound for x in wit["k"] + wit["r"])
    ):
        return False

    # Every commitment must open to the polynomial that is evaluated
    polys = {"a": a_poly, "c1": c1_poly, **wit}
    if any(proof.commits.get(name) != commit_poly(name, poly) for name, poly in polys.items()):
        return False
    alpha = fs_challenge_p("vfhe:" + ":".join(f"{k}={v}" for k, v in sorted(proof.commits.items())))
    if alpha != proof.alpha:
        return False
    if any(proof.evals.get(name) != eval_horner_mod_p(poly, alpha) for name, poly in polys.items()):
        return False

    # Core ring-to-field identity in F_p:
    # a(alpha)*s(alpha) + e(alpha) + Delta*m(alpha) == c1(alpha) + k(alpha)*(alpha^d + 1) + q*r(alpha)
    e = proof.evals
    lhs = (e["a"] * e["s"] + e["e"] + DELTA * e["m"]) % SNARK_P
    alpha_d_plus_1 = (pow(alpha, proof.d, SNARK_P) + 1) % SNARK_P
    rhs = (e["c1"] + e["k"] * alpha_d_plus_1 + MOD_Q * e["r"]) % SNARK_P
    return lhs == rhs


@dataclass
class AffineProof:
    """Two bridge proofs with the same committed weight: a_out = w*a_in and c_out = w*c_in + Delta*b."""

    mask: VFHEProof
    body: VFHEProof


def prove_affine_evaluation(
    ct_in: Tuple[Sequence[int], Sequence[int]], w_poly: Sequence[int], b_poly: Sequence[int]
) -> Tuple[Tuple[List[int], List[int]], AffineProof]:
    """Server side: compute an encryption of w*m + b from an encryption (a, c1) of m, with a proof."""
    zero = [0] * len(w_poly)
    a_out, mask = prove_vfhe_encryption(ct_in[0], w_poly, zero, zero)
    c_out, body = prove_vfhe_encryption(ct_in[1], w_poly, zero, b_poly)
    return (a_out, c_out), AffineProof(mask=mask, body=body)


def verify_affine_evaluation(
    proof: AffineProof,
    ct_in: Tuple[Sequence[int], Sequence[int]],
    ct_out: Tuple[Sequence[int], Sequence[int]],
    weight_bound: int = 1,
) -> bool:
    return (
        proof.mask.commits.get("s") == proof.body.commits.get("s")
        and not any(proof.mask.witness["m"])
        and verify_vfhe_proof(proof.mask, ct_in[0], ct_out[0], err_bound=0, secret_bound=weight_bound)
        and verify_vfhe_proof(proof.body, ct_in[1], ct_out[1], err_bound=0, secret_bound=weight_bound)
    )


def decrypt(ct: Tuple[Sequence[int], Sequence[int]], s_poly: Sequence[int]) -> List[int]:
    """Recover m from c1 - a*s = Delta*m + e."""
    d = len(s_poly)
    _, a_s = poly_divmod_cyclotomic(poly_mul_exact(ct[0], s_poly), d)
    return [((c - x) % MOD_Q * PLAIN_T + MOD_Q // 2) // MOD_Q % PLAIN_T for c, x in zip(ct[1], a_s)]


def run_benchmarks() -> Dict[str, object]:
    """Benchmark vFHE Ring-to-Field bridge across polynomial degrees d."""
    rng = random.Random(2026)
    rows = []
    for d in (16, 32, 64, 128):
        a_poly = [rng.randrange(MOD_Q) for _ in range(d)]
        s_poly = [rng.choice((-1, 0, 1)) for _ in range(d)]
        e_poly = [rng.randint(-4, 4) for _ in range(d)]
        m_poly = [rng.randrange(PLAIN_T) for _ in range(d)]

        t0 = time.perf_counter()
        c1, proof = prove_vfhe_encryption(a_poly, s_poly, e_poly, m_poly)
        prove_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        ok = verify_vfhe_proof(proof, a_poly, c1)
        verify_ms = (time.perf_counter() - t1) * 1000.0
        assert ok

        rows.append(
            {
                "d": d,
                "prove_ms": round(prove_ms, 3),
                "verify_ms": round(verify_ms, 3),
                "constraints_bridge": proof.constraints_bridge,
                "constraints_naive": proof.constraints_naive_schoolbook,
                "reduction_x": round(proof.constraints_naive_schoolbook / proof.constraints_bridge, 1),
            }
        )

    # Soundness check: tamper with ciphertext c1[0]
    bad_c1 = list(c1)
    bad_c1[0] = (bad_c1[0] + 1) % MOD_Q
    tampered_rejected = not verify_vfhe_proof(proof, a_poly, bad_c1)
    assert tampered_rejected

    # Server applies a private sparse weight and bias; the client checks the proof and decrypts
    w_poly = [0] * d
    for pos in rng.sample(range(d), 4):
        w_poly[pos] = rng.choice((-1, 1))
    bias = [rng.randrange(PLAIN_T) for _ in range(d)]
    ct_out, affine = prove_affine_evaluation((a_poly, c1), w_poly, bias)
    _, w_m = poly_divmod_cyclotomic(poly_mul_exact(w_poly, m_poly), d)
    affine_ok = verify_affine_evaluation(affine, (a_poly, c1), ct_out) and decrypt(ct_out, s_poly) == [
        (x + y) % PLAIN_T for x, y in zip(w_m, bias)
    ]
    assert affine_ok

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="vFHE SNARK Constraints: Schwartz-Zippel Bridge vs Naive Schoolbook",
        subtitle="Estimates: 5d + 4 constraints for the bridge, 2d^2 for schoolbook products in the circuit",
        categories=[f"d={r['d']}" for r in rows],
        series=[
            ("vFHE Bridge (O(d))", [r["constraints_bridge"] for r in rows]),
            ("Naive In-Circuit (O(d^2))", [r["constraints_naive"] for r in rows]),
        ],
        y_label="R1CS Constraints",
        out_path=charts_dir / "vfhe_constraint_reduction.svg",
    )
    bar_chart(
        title="vFHE Prover & Verifier Scaling Across Ring Dimension d",
        subtitle="Prover latency in milliseconds for exact cyclotomic lift + Horner evaluation",
        labels=[f"d={r['d']}" for r in rows],
        values=[r["prove_ms"] for r in rows],
        y_label="Prover Time (ms)",
        out_path=charts_dir / "vfhe_prover_latency.svg",
    )

    return {"rows": rows, "tampered_rejected": tampered_rejected, "affine_evaluation_verified": affine_ok}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
