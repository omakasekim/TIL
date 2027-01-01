#!/usr/bin/env python3
"""HyperNova: Customizable Constraint Systems (CCS) & Multi-Folding Simulator.

Implements:
1. Prime-field arithmetic over F_p (p = 2^31 - 1, Mersenne prime) and multilinear
   polynomial extensions (MLEs) over the Boolean hypercube {0, 1}^s.
2. Customizable Constraint System (CCS): generalizes R1CS, Plonkish, and AIR as
   sum_{i=0}^{q-1} c_i * prod_{j in S_i} (M_j * z) = 0.
3. Linearized CCS (LCCS) running instance with random evaluation point r_x and
   target vector v_j = MLE(M_j * z)(r_x).
4. HyperNova Multi-Folding (NIMFS) via sumcheck (Fiat-Shamir) that folds k CCS
   instances into a single running LCCS instance without R1CS cross-term
   commitment blowup, with a verifier that sees only instances and the proof and
   folds homomorphic witness commitments.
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


def _is_prime(n: int) -> bool:
    return n > 1 and all(n % q for q in range(2, int(n**0.5) + 1))


def _commitment_group(order: int) -> Tuple[int, int]:
    """Smallest k with k * order + 1 prime, as (modulus, cofactor k)."""
    k = 2
    while not _is_prime(k * order + 1):
        k += 2
    return k * order + 1, k


COMMIT_Q, COMMIT_COFACTOR = _commitment_group(MOD)
_GENERATORS: List[int] = []


def _generators(count: int) -> List[int]:
    idx = len(_GENERATORS)
    while len(_GENERATORS) < count:
        digest = hashlib.sha256(f"hypernova-pedersen-{idx}".encode()).digest()
        g = pow(int.from_bytes(digest, "big") % COMMIT_Q, COMMIT_COFACTOR, COMMIT_Q)
        if g > 1 and g not in _GENERATORS:
            _GENERATORS.append(g)
        idx += 1
    return _GENERATORS[:count]


def commit_vector(vec: Sequence[int]) -> int:
    """Pedersen-style vector commitment in the order-MOD subgroup of Z_Q* (without blinding).

    Additively homomorphic: commit(v1 + r * v2) == commit(v1) * commit(v2)^r mod Q.
    """
    acc = 1
    for g, v in zip(_generators(len(vec)), vec):
        acc = (acc * pow(g, v % MOD, COMMIT_Q)) % COMMIT_Q
    return acc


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
    """Fresh CCS instance (x, C) for z = (1, x, w) with C = commit(w)."""

    public_io: List[int]
    commitment: int


@dataclass
class LCCSInstance:
    """Linearized CCS running instance (u, x, r_x, v_0..v_{t-1}, C) for z = (u, x, w)."""

    u: int
    public_io: List[int]
    r_x: List[int]
    v: List[int]
    commitment: int


@dataclass
class MultiFoldProof:
    round_evals: List[List[int]]  # per sumcheck round: g(0), g(1), ..., g(d + 1)
    sigma: List[int]  # MLE(M_j z_lccs)(r_x')
    thetas: List[List[int]]  # MLE(M_j z_k)(r_x') for each fresh instance k

    def field_elements(self) -> int:
        return sum(len(e) for e in self.round_evals) + len(self.sigma) + sum(len(t) for t in self.thetas)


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


def _opens(public_io: Sequence[int], commitment: int, u: int, z: Sequence[int]) -> bool:
    """Check z = (u, x, w) and commitment = commit(w)."""
    split = 1 + len(public_io)
    return list(z[:split]) == [u, *public_io] and commit_vector(z[split:]) == commitment


def check_ccs_instance(struct: CCSStructure, inst: CCSInstance, z: Sequence[int]) -> bool:
    return _opens(inst.public_io, inst.commitment, 1, z) and check_ccs(struct, z)


def check_lccs(struct: CCSStructure, inst: LCCSInstance, z: Sequence[int]) -> bool:
    """Check LCCS satisfaction: z opens the instance and MLE(M_j * z)(r_x) == v_j for all j."""
    if not _opens(inst.public_io, inst.commitment, inst.u, z):
        return False
    return all(mle_eval(mat_vec_mul(M, z), inst.r_x) == vj for M, vj in zip(struct.matrices, inst.v))


def make_ccs_from_degree(degree: int, num_rows: int, seed: int) -> Tuple[CCSStructure, List[int]]:
    """Construct a satisfiable degree-d CCS structure and a witness vector z = (1, inputs, outputs).

    Encodes rows of the form: prod_{k=0}^{d-1} (M_k z)[row] - (M_d z)[row] == 0, where M_d
    selects the output wire of the row. For degree=2 this is R1CS (A z * B z - C z = 0); for
    degree=3,4 this models higher-degree Plonkish/AIR custom gates without auxiliary
    flattening variables.
    """
    rng = random.Random(seed)
    inputs = max(7, num_rows + 1)
    n = 1 + inputs + num_rows
    matrices: List[List[List[int]]] = [[[0] * n for _ in range(num_rows)] for _ in range(degree + 1)]
    for row in range(num_rows):
        for k in range(degree):
            matrices[k][row][1 + ((row + k) % inputs)] = rng.randrange(1, 17)
        matrices[degree][row][1 + inputs + row] = 1

    multisets = [list(range(degree)), [degree]]
    constants = [1, MOD - 1]
    struct = CCSStructure(m=num_rows, n=n, matrices=matrices, multisets=multisets, constants=constants)
    return struct, make_ccs_witness(struct, seed + 1)


def make_ccs_witness(struct: CCSStructure, seed: int) -> List[int]:
    """Solve a structure from `make_ccs_from_degree` for fresh pseudorandom inputs."""
    rng = random.Random(seed)
    z = [1] + [rng.randrange(1, MOD) for _ in range(struct.n - 1 - struct.m)] + [0] * struct.m
    factors = [mat_vec_mul(M, z) for M in struct.matrices[:-1]]
    for row in range(struct.m):
        out = 1
        for column in factors:
            out = (out * column[row]) % MOD
        z[struct.n - struct.m + row] = out
    assert check_ccs(struct, z)
    return z


NUM_PUBLIC = 1


def make_ccs_instance(z: Sequence[int]) -> CCSInstance:
    """Instance whose public input is the first input wire."""
    return CCSInstance(public_io=list(z[1 : 1 + NUM_PUBLIC]), commitment=commit_vector(z[1 + NUM_PUBLIC :]))


def make_lccs_instance(struct: CCSStructure, z: Sequence[int], r_x: Sequence[int]) -> LCCSInstance:
    v = [mle_eval(mat_vec_mul(M, z), r_x) for M in struct.matrices]
    return LCCSInstance(z[0], list(z[1 : 1 + NUM_PUBLIC]), list(r_x), v, commit_vector(z[1 + NUM_PUBLIC :]))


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


def _build_eq_table(pt: Sequence[int]) -> List[int]:
    """eq~(pt, x) for all x in {0, 1}^s (LSB-first to match mle_eval)."""
    tbl = [1]
    for pi in reversed(pt):
        one_m = (1 - pi) % MOD
        tbl = [w for v in tbl for w in ((v * one_m) % MOD, (v * pi) % MOD)]
    return tbl


def _start_transcript(
    struct: CCSStructure, lccs_inst: LCCSInstance, ccs_insts: Sequence[CCSInstance]
) -> Tuple[List[str], int, List[int]]:
    """Bind the full statement and derive gamma and beta."""
    transcript = [
        f"ccs:{struct.m}:{struct.n}:{struct.multisets}:{struct.constants}",
        f"lccs:{lccs_inst.u}:{lccs_inst.public_io}:{lccs_inst.r_x}:{lccs_inst.v}:{lccs_inst.commitment}",
    ]
    transcript += [f"fresh:{inst.public_io}:{inst.commitment}" for inst in ccs_insts]
    gamma = fiat_shamir_challenge(transcript + ["gamma"], 1)[0]
    beta = fiat_shamir_challenge(transcript + ["beta"], struct.s)
    return transcript, gamma, beta


def _ccs_combination(struct: CCSStructure, values: Sequence[int]) -> int:
    """sum_i c_i * prod_{j in S_i} values[j]."""
    acc = 0
    for ci, ms in zip(struct.constants, struct.multisets):
        prod = ci % MOD
        for j in ms:
            prod = (prod * values[j]) % MOD
        acc = (acc + prod) % MOD
    return acc


def _fold_challenge(transcript: List[str], proof: MultiFoldProof) -> int:
    """rho must depend on every claimed evaluation, or they could be chosen after seeing it."""
    return fiat_shamir_challenge(transcript + [f"rho:{proof.sigma}:{proof.thetas}"], 1)[0]


def hypernova_prove_fold(
    struct: CCSStructure,
    lccs_inst: LCCSInstance,
    lccs_z: Sequence[int],
    ccs_instances: Sequence[Tuple[CCSInstance, Sequence[int]]],
) -> Tuple[MultiFoldProof, List[int]]:
    """Run the sumcheck prover and return (proof, folded_witness)."""
    mu = len(ccs_instances)
    t = len(struct.matrices)
    eval_deg = struct.degree + 1  # round polynomials have degree d + 1
    transcript, gamma, beta = _start_transcript(struct, lccs_inst, [inst for inst, _ in ccs_instances])

    cur_eq_rx = _build_eq_table(lccs_inst.r_x)
    cur_eq_beta = _build_eq_table(beta)
    cur_lccs = [mat_vec_mul(M, lccs_z) for M in struct.matrices]
    cur_ccs = [[mat_vec_mul(M, z) for M in struct.matrices] for _, z in ccs_instances]
    gammas = [1]
    for _ in range(t + mu - 1):
        gammas.append((gammas[-1] * gamma) % MOD)

    rounds: List[List[int]] = []
    for _ in range(struct.s):
        half = len(cur_eq_rx) // 2
        # Evaluate the round polynomial at X = 0, 1, ..., eval_deg
        round_evals = []
        for x_pt in range(eval_deg + 1):
            one_m = (1 - x_pt) % MOD
            acc = 0
            for idx in range(half):
                i0, i1 = 2 * idx, 2 * idx + 1
                erx = (one_m * cur_eq_rx[i0] + x_pt * cur_eq_rx[i1]) % MOD
                eb = (one_m * cur_eq_beta[i0] + x_pt * cur_eq_beta[i1]) % MOD
                # LCCS linear term: sum_j gamma^j * eq(r_x, x) * M_j z_lccs(x)
                linear = sum(g * (one_m * tbl[i0] + x_pt * tbl[i1]) for g, tbl in zip(gammas, cur_lccs))
                acc = (acc + erx * (linear % MOD)) % MOD
                # CCS terms: sum_k gamma^{t+k} * eq(beta, x) * Q_k(x)
                for k in range(mu):
                    row = [(one_m * tbl[i0] + x_pt * tbl[i1]) % MOD for tbl in cur_ccs[k]]
                    acc = (acc + gammas[t + k] * eb % MOD * _ccs_combination(struct, row)) % MOD
            round_evals.append(acc)
        rounds.append(round_evals)
        transcript.append(",".join(str(v) for v in round_evals))
        r_i = fiat_shamir_challenge(transcript, 1)[0]
        cur_eq_rx = _fold_eval_table(cur_eq_rx, r_i)
        cur_eq_beta = _fold_eval_table(cur_eq_beta, r_i)
        cur_lccs = [_fold_eval_table(tbl, r_i) for tbl in cur_lccs]
        cur_ccs = [[_fold_eval_table(tbl, r_i) for tbl in tables] for tables in cur_ccs]

    proof = MultiFoldProof(rounds, [tbl[0] for tbl in cur_lccs], [[tbl[0] for tbl in tables] for tables in cur_ccs])
    rho = _fold_challenge(transcript, proof)
    folded_z = list(lccs_z)
    rho_pow = rho
    for _, z in ccs_instances:
        folded_z = [(a + rho_pow * b) % MOD for a, b in zip(folded_z, z)]
        rho_pow = (rho_pow * rho) % MOD
    return proof, folded_z


def hypernova_verify_fold(
    struct: CCSStructure,
    lccs_inst: LCCSInstance,
    ccs_insts: Sequence[CCSInstance],
    proof: MultiFoldProof,
) -> LCCSInstance:
    """Check the sumcheck from instances and proof alone; return the folded instance.

    Raises ValueError if any check fails.
    """
    t = len(struct.matrices)
    if (
        len(proof.round_evals) != struct.s
        or any(len(e) != struct.degree + 2 for e in proof.round_evals)
        or len(proof.sigma) != t
        or len(proof.thetas) != len(ccs_insts)
        or any(len(theta) != t for theta in proof.thetas)
    ):
        raise ValueError("Malformed proof")
    transcript, gamma, beta = _start_transcript(struct, lccs_inst, ccs_insts)

    # Claimed sum T = sum_j gamma^j * v_j (the CCS part sums to 0 for valid instances)
    claim = 0
    for vj in reversed(lccs_inst.v):
        claim = (claim * gamma + vj) % MOD
    r_x_prime: List[int] = []
    for rnd, round_evals in enumerate(proof.round_evals):
        if (round_evals[0] + round_evals[1]) % MOD != claim:
            raise ValueError(f"Sumcheck round {rnd} consistency failed: invalid witness")
        transcript.append(",".join(str(v) for v in round_evals))
        r_i = fiat_shamir_challenge(transcript, 1)[0]
        r_x_prime.append(r_i)
        claim = _lagrange_eval(round_evals, r_i)

    e1 = eq_mle(lccs_inst.r_x, r_x_prime)
    e2 = eq_mle(beta, r_x_prime)
    expected = 0
    for theta in reversed(proof.thetas):
        expected = (expected * gamma + e2 * _ccs_combination(struct, theta)) % MOD
    for sj in reversed(proof.sigma):
        expected = (expected * gamma + e1 * sj) % MOD
    if expected != claim:
        raise ValueError("Final sumcheck evaluation check failed")

    rho = _fold_challenge(transcript, proof)
    u, public_io, v, commitment = lccs_inst.u, list(lccs_inst.public_io), list(proof.sigma), lccs_inst.commitment
    rho_pow = rho
    for inst, theta in zip(ccs_insts, proof.thetas):
        u = (u + rho_pow) % MOD
        public_io = [(a + rho_pow * b) % MOD for a, b in zip(public_io, inst.public_io)]
        v = [(a + rho_pow * b) % MOD for a, b in zip(v, theta)]
        commitment = (commitment * pow(inst.commitment, rho_pow, COMMIT_Q)) % COMMIT_Q
        rho_pow = (rho_pow * rho) % MOD
    return LCCSInstance(u=u, public_io=public_io, r_x=r_x_prime, v=v, commitment=commitment)


def hypernova_multifold(
    struct: CCSStructure,
    lccs_inst: LCCSInstance,
    lccs_z: Sequence[int],
    ccs_instances: Sequence[Tuple[CCSInstance, Sequence[int]]],
) -> Tuple[LCCSInstance, List[int], Dict[str, int]]:
    """Fold 1 running LCCS instance with mu CCS instances: prove, then verify.

    Returns (folded_lccs_instance, folded_witness, metrics_dict).
    """
    mu, s, d, t = len(ccs_instances), struct.s, struct.degree, len(struct.matrices)
    proof, folded_z = hypernova_prove_fold(struct, lccs_inst, lccs_z, ccs_instances)
    folded_inst = hypernova_verify_fold(struct, lccs_inst, [inst for inst, _ in ccs_instances], proof)
    metrics = {
        "mu": mu,
        "degree": d,
        "sumcheck_rounds": s,
        "proof_field_elems": proof.field_elements(),
        # Operation count by formula: s rounds of d + 4, then the final evaluation check
        "verifier_field_ops": s * (d + 4) + 2 * s + t + mu * len(struct.multisets) * d,
        "cross_term_commitments": 0,  # the proof holds field elements only
    }
    return folded_inst, folded_z, metrics


def run_benchmarks() -> Dict[str, object]:
    """Run HyperNova multi-folding benchmarks across arities and gate degrees."""
    arity_results: List[Dict[str, object]] = []
    for mu in (1, 2, 4, 8):
        struct, z0 = make_ccs_from_degree(degree=2, num_rows=16, seed=100 + mu)
        running = make_lccs_instance(struct, z0, fiat_shamir_challenge([f"init-{mu}"], struct.s))
        assert check_lccs(struct, running, z0)

        # mu independent CCS instances on the same structure
        witnesses = [make_ccs_witness(struct, seed=1000 * mu + k) for k in range(mu)]
        ccs_batch = [(make_ccs_instance(z), z) for z in witnesses]
        assert all(check_ccs_instance(struct, inst, z) for inst, z in ccs_batch)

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
        running = make_lccs_instance(struct, z0, fiat_shamir_challenge([f"deg-{deg}"], struct.s))
        z1 = make_ccs_witness(struct, seed=300 + deg)
        ccs_pair = [(make_ccs_instance(z1), z1)]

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
    run_snd = make_lccs_instance(s_snd, z_snd, fiat_shamir_challenge(["sound"], s_snd.s))
    bad_z = list(z_snd)
    bad_z[1] = (bad_z[1] + 1) % MOD
    assert not check_ccs(s_snd, bad_z)
    tampered_rejected = False
    try:
        hypernova_multifold(s_snd, run_snd, z_snd, [(make_ccs_instance(bad_z), bad_z)])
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
