#!/usr/bin/env python3
"""HyperNova: Customizable Constraint Systems (CCS) & Multi-Folding Simulator.

Implements:
1. Prime-field arithmetic over F_p (p = 2^31 - 1, Mersenne prime) and multilinear
   polynomial extensions (MLEs) over the Boolean hypercube {0, 1}^s.
2. Customizable Constraint System (CCS): generalizes R1CS, Plonkish, and AIR as
   sum_{i=0}^{q-1} c_i * prod_{j in S_i} (M_j * z) = 0.
3. Linearized CCS (LCCS) running instance with random evaluation point r_x and
   target vector v_j = MLE(M_j * z)(r_x).
4. HyperNova Multi-Folding (NIMFS) via interactive sumcheck (Fiat-Shamir) that
   folds k CCS instances into a single running LCCS instance without R1CS
   cross-term commitment blowup, plus sound verification and soundness rejection
   of invalid witnesses.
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

MOD = (1 << 31) - 1  # 2147483647 (Mersenne prime)


def f_add(a: int, b: int) -> int:
    return (a + b) % MOD


def f_sub(a: int, b: int) -> int:
    return (a - b) % MOD


def f_mul(a: int, b: int) -> int:
    return (a * b) % MOD


def f_inv(a: int) -> int:
    if a % MOD == 0:
        raise ZeroDivisionError("Zero has no inverse in F_p")
    return pow(a % MOD, MOD - 2, MOD)


def eq_mle(x: Sequence[int], y: Sequence[int]) -> int:
    """Evaluate multilinear equality polynomial eq~(x, y) over F_p."""
    acc = 1
    for xi, yi in zip(x, y):
        term = (xi * yi + (1 - xi) * (1 - yi)) % MOD
        acc = (acc * term) % MOD
    return acc


def mle_eval(vec: Sequence[int], r: Sequence[int]) -> int:
    """Evaluate multilinear extension of vec (length 2^s) at point r in F_p^s."""
    n = len(vec)
    assert n == (1 << len(r))
    cur = [v % MOD for v in vec]
    for ri in r:
        one_minus = (1 - ri) % MOD
        nxt = []
        for i in range(0, len(cur), 2):
            nxt.append((one_minus * cur[i] + ri * cur[i + 1]) % MOD)
        cur = nxt
    return cur[0]


def mat_vec_mul(mat: Sequence[Sequence[int]], vec: Sequence[int]) -> List[int]:
    """Sparse-friendly dense matrix-vector product mod MOD."""
    out: List[int] = []
    for row in mat:
        s = 0
        for a, b in zip(row, vec):
            if a and b:
                s = (s + a * b) % MOD
        out.append(s)
    return out


def commit_vector(vec: Sequence[int], salt: str = "ccs") -> str:
    """Deterministic binding commitment to a field vector (hash-based placeholder for Pedersen)."""
    h = hashlib.sha256(salt.encode())
    for v in vec:
        h.update(int(v % MOD).to_bytes(4, "big"))
    return h.hexdigest()[:16]


def fiat_shamir_challenge(transcript: Sequence[str], count: int = 1) -> List[int]:
    out: List[int] = []
    base = "|".join(transcript).encode()
    for i in range(count):
        digest = hashlib.sha256(base + f":{i}".encode()).digest()
        val = int.from_bytes(digest[:8], "big") % MOD
        out.append(val if val != 0 else 1)
    return out


@dataclass
class CCSStructure:
    """CCS structure S = (m, n, t, q, d, M_0..M_{t-1}, S_0..S_{q-1}, c_0..c_{q-1})."""

    m: int  # number of rows (power of 2)
    n: int  # witness+io vector length
    matrices: List[List[List[int]]]  # t matrices of shape m x n
    multisets: List[List[int]]  # q multisets of matrix indices
    constants: List[int]  # q scalar constants c_i

    @property
    def s(self) -> int:
        return self.m.bit_length() - 1

    @property
    def degree(self) -> int:
        return max(len(ms) for ms in self.multisets)


@dataclass
class CCSInstance:
    public_io: List[int]
    commitment: str


@dataclass
class LCCSInstance:
    """Linearized CCS running instance (u, x, r_x, v_0..v_{t-1}, commitment)."""

    u: int
    public_io: List[int]
    r_x: List[int]
    v: List[int]
    commitment: str


def check_ccs(struct: CCSStructure, z: Sequence[int]) -> bool:
    """Check sum_{i=0}^{q-1} c_i * prod_{j in S_i} (M_j * z) == 0 row-by-row."""
    mzs = [mat_vec_mul(M, z) for M in struct.matrices]
    for row in range(struct.m):
        acc = 0
        for ci, ms in zip(struct.constants, struct.multisets):
            prod = ci % MOD
            for j in ms:
                prod = (prod * mzs[j][row]) % MOD
            acc = (acc + prod) % MOD
        if acc != 0:
            return False
    return True


def check_lccs(struct: CCSStructure, inst: LCCSInstance, z: Sequence[int]) -> bool:
    """Check LCCS satisfaction: MLE(M_j * z)(r_x) == v_j for all j."""
    for j, M in enumerate(struct.matrices):
        mz = mat_vec_mul(M, z)
        if mle_eval(mz, inst.r_x) != inst.v[j] % MOD:
            return False
    return True


def make_ccs_from_degree(degree: int, num_rows: int, seed: int) -> Tuple[CCSStructure, List[int]]:
    """Construct a satisfiable degree-d CCS structure and witness vector z.

    Encodes rows of the form: prod_{k=0}^{d-1} (M_k z)[row] - (M_d z)[row] == 0.
    For degree=2 this is R1CS (A z * B z - C z = 0); for degree=3,4 this models
    higher-degree Plonkish/AIR custom gates without auxiliary flattening variables.
    """
    rng = random.Random(seed)
    t = degree + 1
    # Witness z = [1, w_0, w_1, ..., w_{n-2}]
    n = max(8, num_rows + 2)
    z = [1] + [rng.randrange(1, 500) for _ in range(n - 1)]

    matrices: List[List[List[int]]] = [[[0] * n for _ in range(num_rows)] for _ in range(t)]
    for row in range(num_rows):
        prod_val = 1
        for k in range(degree):
            col = 1 + ((row + k) % (n - 1))
            coeff = rng.randrange(1, 17)
            matrices[k][row][col] = coeff
            prod_val = (prod_val * ((coeff * z[col]) % MOD)) % MOD
        # Set last matrix M_d so that (M_d z)[row] == prod_val via constant column 0 (z[0] = 1)
        matrices[degree][row][0] = prod_val

    multisets = [list(range(degree)), [degree]]
    constants = [1, MOD - 1]
    struct = CCSStructure(m=num_rows, n=n, matrices=matrices, multisets=multisets, constants=constants)
    assert check_ccs(struct, z)
    return struct, z


def _lagrange_eval(points_y: Sequence[int], x: int) -> int:
    """Evaluate univariate polynomial given values at x = 0, 1, ..., d."""
    d = len(points_y) - 1
    total = 0
    for i in range(d + 1):
        num = 1
        den = 1
        for j in range(d + 1):
            if i != j:
                num = (num * (x - j)) % MOD
                den = (den * (i - j)) % MOD
        total = (total + points_y[i] * num * f_inv(den)) % MOD
    return total


def _fold_eval_table(table: Sequence[int], r: int) -> List[int]:
    one_minus = (1 - r) % MOD
    return [(one_minus * table[i] + r * table[i + 1]) % MOD for i in range(0, len(table), 2)]


def hypernova_multifold(
    struct: CCSStructure,
    lccs_inst: LCCSInstance,
    lccs_z: Sequence[int],
    ccs_instances: Sequence[Tuple[CCSInstance, Sequence[int]]],
) -> Tuple[LCCSInstance, List[int], Dict[str, int]]:
    """Fold 1 running LCCS instance with mu CCS instances using HyperNova sumcheck.

    Returns (folded_lccs_instance, folded_witness, metrics_dict).
    """
    mu = len(ccs_instances)
    t = len(struct.matrices)
    s = struct.s
    d = struct.degree
    transcript = [lccs_inst.commitment] + [inst.commitment for inst, _ in ccs_instances]

    # Challenges gamma, beta from Fiat-Shamir
    gamma = fiat_shamir_challenge(transcript + ["gamma"], 1)[0]
    beta = fiat_shamir_challenge(transcript + ["beta"], s)

    # Precompute M_j * z tables over {0, 1}^s
    lccs_mzs = [mat_vec_mul(M, lccs_z) for M in struct.matrices]
    ccs_mzs_list = [[mat_vec_mul(M, z) for M in struct.matrices] for _, z in ccs_instances]

    # Equality polynomial tables eq~(r_x, x) and eq~(beta, x) over x in {0, 1}^s (LSB-first to match mle_eval)
    def build_eq_table(pt: Sequence[int]) -> List[int]:
        tbl = [1]
        for pi in reversed(pt):
            one_m = (1 - pi) % MOD
            nxt = []
            for v in tbl:
                nxt.append((v * one_m) % MOD)
                nxt.append((v * pi) % MOD)
            tbl = nxt
        return tbl

    eq_rx = build_eq_table(lccs_inst.r_x)
    eq_beta = build_eq_table(beta)

    # Claimed sum T = sum_{j=0}^{t-1} gamma^j * v_j (since CCS part sums to 0)
    claimed_sum = 0
    g_pow = 1
    for j in range(t):
        claimed_sum = (claimed_sum + g_pow * lccs_inst.v[j]) % MOD
        g_pow = (g_pow * gamma) % MOD

    # Sumcheck rounds over s variables; univariate polynomial degree per round is d + 1
    eval_deg = d + 1
    r_x_prime: List[int] = []
    prover_field_ops = 0
    verifier_field_ops = 0
    proof_field_elems = 0

    cur_eq_rx = eq_rx
    cur_eq_beta = eq_beta
    cur_lccs = [list(tbl) for tbl in lccs_mzs]
    cur_ccs = [[list(tbl) for tbl in mzs] for mzs in ccs_mzs_list]
    cur_claim = claimed_sum

    for rnd in range(s):
        half = len(cur_eq_rx) // 2
        # Evaluate univariate round polynomial g_rnd(X) at X = 0, 1, ..., eval_deg
        round_evals = [0] * (eval_deg + 1)
        for x_pt in range(eval_deg + 1):
            one_m = (1 - x_pt) % MOD
            acc = 0
            for idx in range(half):
                i0, i1 = 2 * idx, 2 * idx + 1
                erx = (one_m * cur_eq_rx[i0] + x_pt * cur_eq_rx[i1]) % MOD
                eb = (one_m * cur_eq_beta[i0] + x_pt * cur_eq_beta[i1]) % MOD

                # LCCS linear term: sum_j gamma^j * eq(r_x, x) * M_j z_lccs(x)
                g_p = 1
                l_term = 0
                for j in range(t):
                    mj_val = (one_m * cur_lccs[j][i0] + x_pt * cur_lccs[j][i1]) % MOD
                    l_term = (l_term + g_p * mj_val) % MOD
                    g_p = (g_p * gamma) % MOD
                acc = (acc + erx * l_term) % MOD

                # CCS polynomial terms: sum_{k=0}^{mu-1} gamma^{t+k} * eq(beta, x) * Q_k(x)
                for k in range(mu):
                    qk = 0
                    for ci, ms in zip(struct.constants, struct.multisets):
                        prod = ci % MOD
                        for j in ms:
                            mj_val = (one_m * cur_ccs[k][j][i0] + x_pt * cur_ccs[k][j][i1]) % MOD
                            prod = (prod * mj_val) % MOD
                        qk = (qk + prod) % MOD
                    acc = (acc + g_p * eb * qk) % MOD
                    g_p = (g_p * gamma) % MOD
                    prover_field_ops += t + len(struct.multisets) * d
            round_evals[x_pt] = acc

        proof_field_elems += len(round_evals)
        # Verifier checks g_rnd(0) + g_rnd(1) == cur_claim
        verifier_field_ops += eval_deg + 3
        if (round_evals[0] + round_evals[1]) % MOD != cur_claim:
            raise ValueError(f"Sumcheck round {rnd} consistency failed: invalid witness")

        transcript.append(",".join(str(v) for v in round_evals))
        r_i = fiat_shamir_challenge(transcript, 1)[0]
        r_x_prime.append(r_i)
        cur_claim = _lagrange_eval(round_evals, r_i)

        # Fold tables for next round
        cur_eq_rx = _fold_eval_table(cur_eq_rx, r_i)
        cur_eq_beta = _fold_eval_table(cur_eq_beta, r_i)
        cur_lccs = [_fold_eval_table(tbl, r_i) for tbl in cur_lccs]
        cur_ccs = [[_fold_eval_table(tbl, r_i) for tbl in mzs] for mzs in cur_ccs]

    # Final evaluation values sigma_j = MLE(M_j z_lccs)(r_x'), theta_{k,j} = MLE(M_j z_ccs_k)(r_x')
    sigma = [cur_lccs[j][0] for j in range(t)]
    thetas = [[cur_ccs[k][j][0] for j in range(t)] for k in range(mu)]
    proof_field_elems += t * (1 + mu)

    # Verifier checks final sumcheck claim against sigma and thetas
    e1 = eq_mle(lccs_inst.r_x, r_x_prime)
    e2 = eq_mle(beta, r_x_prime)
    g_p = 1
    expected_final = 0
    for j in range(t):
        expected_final = (expected_final + g_p * e1 * sigma[j]) % MOD
        g_p = (g_p * gamma) % MOD
    for k in range(mu):
        qk = 0
        for ci, ms in zip(struct.constants, struct.multisets):
            prod = ci % MOD
            for j in ms:
                prod = (prod * thetas[k][j]) % MOD
            qk = (qk + prod) % MOD
        expected_final = (expected_final + g_p * e2 * qk) % MOD
        g_p = (g_p * gamma) % MOD
    verifier_field_ops += 2 * s + t + mu * len(struct.multisets) * d

    if expected_final != cur_claim:
        raise ValueError("Final sumcheck evaluation check failed")

    # Random linear combination challenge rho to fold (1 + mu) instances into 1 LCCS
    transcript.append("rho:" + ",".join(str(x) for x in sigma))
    rho = fiat_shamir_challenge(transcript, 1)[0]

    folded_z = list(lccs_z)
    folded_v = list(sigma)
    folded_io = list(lccs_inst.public_io)
    folded_u = lccs_inst.u

    rho_pow = rho
    for k, (c_inst, c_z) in enumerate(ccs_instances):
        folded_u = (folded_u + rho_pow) % MOD
        folded_io = [(a + rho_pow * b) % MOD for a, b in zip(folded_io, c_inst.public_io)]
        folded_z = [(a + rho_pow * b) % MOD for a, b in zip(folded_z, c_z)]
        folded_v = [(a + rho_pow * b) % MOD for a, b in zip(folded_v, thetas[k])]
        rho_pow = (rho_pow * rho) % MOD

    folded_inst = LCCSInstance(
        u=folded_u,
        public_io=folded_io,
        r_x=r_x_prime,
        v=folded_v,
        commitment=commit_vector(folded_z, "lccs_folded"),
    )
    metrics = {
        "mu": mu,
        "degree": d,
        "sumcheck_rounds": s,
        "proof_field_elems": proof_field_elems,
        "prover_field_ops": prover_field_ops,
        "verifier_field_ops": verifier_field_ops,
        "cross_term_commitments": 0,  # HyperNova requires ZERO cross-term commitments!
    }
    return folded_inst, folded_z, metrics


def run_benchmarks() -> Dict[str, object]:
    """Run HyperNova multi-folding benchmarks across arities and gate degrees."""
    arity_results: List[Dict[str, object]] = []
    for mu in (1, 2, 4, 8):
        struct, z0 = make_ccs_from_degree(degree=2, num_rows=16, seed=100 + mu)
        r0 = fiat_shamir_challenge([f"init-{mu}"], struct.s)
        v0 = [mle_eval(mat_vec_mul(M, z0), r0) for M in struct.matrices]
        running = LCCSInstance(u=1, public_io=[z0[0]], r_x=r0, v=v0, commitment=commit_vector(z0, "lccs0"))
        assert check_lccs(struct, running, z0)

        # Build mu independent CCS instances on the same structure
        ccs_batch: List[Tuple[CCSInstance, List[int]]] = []
        for k in range(mu):
            # Generate another valid witness on the same structure by scaling witness columns
            scale = k + 2
            z_k = [1] + [(v * scale) % MOD for v in z0[1:]]
            # Re-solve M_d column 0 for each instance or use same z0 scaled linearly when degree=1;
            # For degree-2 R1CS, scaling z[1:] by scale scales A*z*B*z by scale^2, so adjust z[0] = scale^2.
            z_k[0] = (scale * scale) % MOD
            assert check_ccs(struct, z_k)
            ccs_batch.append((CCSInstance(public_io=[z_k[0]], commitment=commit_vector(z_k, f"ccs{k}")), z_k))

        t0 = time.perf_counter()
        folded_inst, folded_z, metrics = hypernova_multifold(struct, running, z0, ccs_batch)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert check_lccs(struct, folded_inst, folded_z)

        # Compare against Nova-style pairwise R1CS folding: requires mu cross-term commitments (1 per fold)
        # and for degree d > 2 requires (d - 1) auxiliary cross-terms per fold.
        arity_results.append(
            {
                "mu": mu,
                "elapsed_ms": round(elapsed_ms, 3),
                "proof_field_elems": metrics["proof_field_elems"],
                "verifier_field_ops": metrics["verifier_field_ops"],
                "hypernova_cross_commits": 0,
                "nova_cross_commits": mu,
            }
        )

    degree_results: List[Dict[str, object]] = []
    for deg in (2, 3, 4, 5):
        struct, z0 = make_ccs_from_degree(degree=deg, num_rows=16, seed=200 + deg)
        r0 = fiat_shamir_challenge([f"deg-{deg}"], struct.s)
        v0 = [mle_eval(mat_vec_mul(M, z0), r0) for M in struct.matrices]
        running = LCCSInstance(u=1, public_io=[z0[0]], r_x=r0, v=v0, commitment=commit_vector(z0, "lccs_deg"))

        scale = 3
        z1 = [pow(scale, deg, MOD)] + [(v * scale) % MOD for v in z0[1:]]
        assert check_ccs(struct, z1)
        ccs_pair = [(CCSInstance(public_io=[z1[0]], commitment=commit_vector(z1, "ccs_deg")), z1)]

        folded_inst, folded_z, metrics = hypernova_multifold(struct, running, z0, ccs_pair)
        assert check_lccs(struct, folded_inst, folded_z)

        # Equivalent R1CS flattening requires (deg - 1) * num_rows constraints vs num_rows in CCS
        degree_results.append(
            {
                "degree": deg,
                "ccs_rows": struct.m,
                "r1cs_flattened_rows": struct.m * (deg - 1),
                "proof_field_elems": metrics["proof_field_elems"],
                "hypernova_cross_commits": 0,
                "sangria_cross_commits": deg - 1,
            }
        )

    # Soundness check: tampered CCS witness MUST be rejected by sumcheck verifier
    s_snd, z_snd = make_ccs_from_degree(degree=2, num_rows=8, seed=77)
    r_snd = fiat_shamir_challenge(["sound"], s_snd.s)
    v_snd = [mle_eval(mat_vec_mul(M, z_snd), r_snd) for M in s_snd.matrices]
    run_snd = LCCSInstance(u=1, public_io=[z_snd[0]], r_x=r_snd, v=v_snd, commitment=commit_vector(z_snd, "snd"))
    bad_z = list(z_snd)
    bad_z[1] = (bad_z[1] + 1) % MOD
    assert not check_ccs(s_snd, bad_z)
    tampered_rejected = False
    try:
        hypernova_multifold(s_snd, run_snd, z_snd, [(CCSInstance([bad_z[0]], commit_vector(bad_z, "bad")), bad_z)])
    except ValueError:
        tampered_rejected = True
    assert tampered_rejected

    return {
        "arity_results": arity_results,
        "degree_results": degree_results,
        "tampered_rejected": tampered_rejected,
    }


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    grouped_bar_chart(
        title="HyperNova CCS vs. R1CS Flattening Across Gate Degrees",
        subtitle="Constraint rows needed for 16 custom degree-d gates (CCS native vs. R1CS quadratic flattening)",
        categories=[f"deg={r['degree']}" for r in res["degree_results"]],
        series=[
            ("HyperNova CCS Rows", [r["ccs_rows"] for r in res["degree_results"]]),
            ("R1CS Flattened Rows", [r["r1cs_flattened_rows"] for r in res["degree_results"]]),
        ],
        y_label="Constraint Rows",
        out_path=out_dir / "ccs_vs_r1cs_rows.svg",
    )

    bar_chart(
        title="HyperNova Multi-Folding Proof Size by Batch Arity (mu)",
        subtitle="Total field elements in NIMFS sumcheck proof (0 cross-term commitments for all mu)",
        labels=[f"mu={r['mu']}" for r in res["arity_results"]],
        values=[r["proof_field_elems"] for r in res["arity_results"]],
        y_label="Proof Field Elements",
        out_path=out_dir / "multifold_proof_size.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
