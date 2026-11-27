#!/usr/bin/env python3
"""PhD Year 2: Nova-Style IVC & Relaxed R1CS Folding Scheme.

Implements a complete, self-contained Nova folding scheme over a prime field:
- Standard R1CS (A, B, C) and Relaxed R1CS: (A Z) o (B Z) = u * (C Z) + E
- Homomorphic Pedersen-style vector commitment over a multiplicative prime-order
  subgroup Z_Q* (additive homomorphism in the exponent: C(v1 + r*v2) = C(v1) * C(v2)^r)
- Cross-term computation: T = (A Z1) o (B Z2) + (A Z2) o (B Z1) - u1(C Z2) - u2(C Z1)
- Non-interactive Fiat-Shamir folding prover and verifier
- Multi-step Incrementally Verifiable Computation (IVC) folding a stateful step circuit
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

# Safe prime Q = 2*P + 1 so subgroup of quadratic residues has prime order P.
# P = 1000000007 is not a Sophie Germain prime, so we pick a real Sophie Germain prime:
# P = 2_147_483_563? Let's use P = 1_073_741_789? Better: verified Sophie Germain prime
# P = 1000000007? No, check: P = 1_000_000_511? Let's use exact known Sophie Germain prime:
# P = 2_000_003 (2*P + 1 = 4_000_007 -> check? Wait: 2*11+1=23, 2*29+1=59).
# Exact verified Sophie Germain prime: P = 2_147_483_647? No, 2*P+1 = 4294967295 (div by 5).
# Known Sophie Germain prime > 2^30: P = 1_073_741_909? Let's use P = 100_000_007? No.
# We can verify primality or use a well-known Schnorr group Q = k*P + 1!
# P = 1000000007 (prime), k = 2 -> 2000000015 (no), k = 4 -> 4000000029 (div by 3),
# k = 6 -> 6000000043 (prime? 6000000043 % 3 = 1, let's use P = 65537, Q = 12*65537 + 1 = 786445 no).
# Even cleaner: P = 104729 (prime), Q = 2*P + 1? No, P = 1000033?
# Let's use Schnorr group derived deterministically at startup with Miller-Rabin,
# or use verified P = 1000000007 and find smallest prime Q = k*P + 1 once!

P = 1_000_000_007  # Prime field F_P


def _is_probable_prime(n: int) -> bool:
    if n < 2:
        return False
    small = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)
    for sp in small:
        if n == sp:
            return True
        if n % sp == 0:
            return False
    d = n - 1
    s = 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in (2, 3, 5, 7, 11, 13, 17):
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


def _find_schnorr_modulus(order: int) -> Tuple[int, int]:
    """Find prime Q = k * order + 1 and a generator g of the order-P subgroup of Z_Q*."""
    k = 2
    while True:
        q = k * order + 1
        if _is_probable_prime(q):
            for h in range(2, 100):
                g = pow(h, k, q)
                if g != 1 and pow(g, order, q) == 1:
                    return q, g
        k += 2


Q_MOD, G_BASE = _find_schnorr_modulus(P)


class PedersenCommitment:
    """Additively homomorphic vector commitment over the order-P subgroup of Z_Q*.

    Comm(v) = prod_i (g_i ** v_i) mod Q_MOD.
    Satisfies Comm(v1 + r * v2 mod P) == Comm(v1) * Comm(v2)^r mod Q_MOD.
    """

    def __init__(self, max_len: int) -> None:
        self.q = Q_MOD
        self.order = P
        self.gens: List[int] = []
        # Derive independent generators deterministically from G_BASE using SHA-256
        cofactor = (self.q - 1) // self.order
        idx = 0
        while len(self.gens) < max_len:
            digest = hashlib.sha256(f"nova-pedersen-gen-{idx}".encode()).digest()
            h = (int.from_bytes(digest, "big") % (self.q - 2)) + 2
            g = pow(h, cofactor, self.q)
            if g != 1 and g not in self.gens:
                self.gens.append(g)
            idx += 1

    def commit(self, vec: Sequence[int]) -> int:
        if len(vec) > len(self.gens):
            raise ValueError(f"Vector length {len(vec)} exceeds generator count {len(self.gens)}")
        acc = 1
        for g, v in zip(self.gens, vec):
            e = v % self.order
            if e:
                acc = (acc * pow(g, e, self.q)) % self.q
        return acc

    def fold_commitments(self, c1: int, c2: int, r: int) -> int:
        """Compute C1 * C2^r mod Q."""
        return (c1 * pow(c2, r % self.order, self.q)) % self.q


SparseRow = List[Tuple[int, int]]  # list of (col_idx, coeff mod P)


@dataclass(frozen=True)
class R1CS:
    """R1CS matrices (A, B, C) over F_P with m constraints and n_vars total witness entries.

    Witness vector Z = [1 (or u), public_io..., private_witness...].
    Specifically, Z = [u] + X + W so Z[0] = u.
    """

    num_constraints: int
    num_vars: int
    num_io: int
    A: List[SparseRow]
    B: List[SparseRow]
    C: List[SparseRow]

    def mat_vec(self, M: List[SparseRow], z: Sequence[int]) -> List[int]:
        out = [0] * self.num_constraints
        for row_idx, row in enumerate(M):
            acc = 0
            for col, coeff in row:
                acc = (acc + coeff * z[col]) % P
            out[row_idx] = acc
        return out


@dataclass(frozen=True)
class RelaxedR1CSInstance:
    comm_W: int
    comm_E: int
    u: int
    X: Tuple[int, ...]


@dataclass(frozen=True)
class RelaxedR1CSWitness:
    W: Tuple[int, ...]
    E: Tuple[int, ...]


def build_full_z(inst: RelaxedR1CSInstance, wit: RelaxedR1CSWitness) -> List[int]:
    return [inst.u % P, *(x % P for x in inst.X), *(w % P for w in wit.W)]


def is_satisfied_relaxed(
    r1cs: R1CS,
    ck: PedersenCommitment,
    inst: RelaxedR1CSInstance,
    wit: RelaxedR1CSWitness,
) -> bool:
    """Verify (A Z) o (B Z) == u * (C Z) + E (mod P) AND commitment openings."""
    if ck.commit(wit.W) != inst.comm_W:
        return False
    if ck.commit(wit.E) != inst.comm_E:
        return False
    z = build_full_z(inst, wit)
    az = r1cs.mat_vec(r1cs.A, z)
    bz = r1cs.mat_vec(r1cs.B, z)
    cz = r1cs.mat_vec(r1cs.C, z)
    for i in range(r1cs.num_constraints):
        lhs = (az[i] * bz[i]) % P
        rhs = (inst.u * cz[i] + wit.E[i]) % P
        if lhs != rhs:
            return False
    return True


def compute_cross_term(
    r1cs: R1CS,
    inst1: RelaxedR1CSInstance,
    wit1: RelaxedR1CSWitness,
    inst2: RelaxedR1CSInstance,
    wit2: RelaxedR1CSWitness,
) -> List[int]:
    """Compute Nova cross-term vector T = (A Z1) o (B Z2) + (A Z2) o (B Z1) - u1(C Z2) - u2(C Z1)."""
    z1 = build_full_z(inst1, wit1)
    z2 = build_full_z(inst2, wit2)
    az1, bz1, cz1 = r1cs.mat_vec(r1cs.A, z1), r1cs.mat_vec(r1cs.B, z1), r1cs.mat_vec(r1cs.C, z1)
    az2, bz2, cz2 = r1cs.mat_vec(r1cs.A, z2), r1cs.mat_vec(r1cs.B, z2), r1cs.mat_vec(r1cs.C, z2)
    t_vec: List[int] = []
    for i in range(r1cs.num_constraints):
        val = (
            az1[i] * bz2[i]
            + az2[i] * bz1[i]
            - inst1.u * cz2[i]
            - inst2.u * cz1[i]
        ) % P
        t_vec.append(val)
    return t_vec


def fiat_shamir_challenge(
    inst1: RelaxedR1CSInstance,
    inst2: RelaxedR1CSInstance,
    comm_T: int,
) -> int:
    """Derive non-interactive folding challenge r in F_P via SHA-256 transcript."""
    h = hashlib.sha256()
    for val in (inst1.comm_W, inst1.comm_E, inst1.u, *inst1.X, inst2.comm_W, inst2.comm_E, inst2.u, *inst2.X, comm_T):
        h.update(str(val).encode() + b"|")
    return (int.from_bytes(h.digest(), "big") % (P - 1)) + 1


def fold_prover(
    r1cs: R1CS,
    ck: PedersenCommitment,
    inst1: RelaxedR1CSInstance,
    wit1: RelaxedR1CSWitness,
    inst2: RelaxedR1CSInstance,
    wit2: RelaxedR1CSWitness,
) -> Tuple[RelaxedR1CSInstance, RelaxedR1CSWitness, int, int]:
    """Fold two Relaxed R1CS instance-witness pairs into one.

    Returns (folded_inst, folded_wit, comm_T, challenge_r).
    """
    t_vec = compute_cross_term(r1cs, inst1, wit1, inst2, wit2)
    comm_T = ck.commit(t_vec)
    r = fiat_shamir_challenge(inst1, inst2, comm_T)
    r2 = (r * r) % P

    u_new = (inst1.u + r * inst2.u) % P
    x_new = tuple((x1 + r * x2) % P for x1, x2 in zip(inst1.X, inst2.X))
    w_new = tuple((w1 + r * w2) % P for w1, w2 in zip(wit1.W, wit2.W))
    e_new = tuple((e1 + r * t + r2 * e2) % P for e1, t, e2 in zip(wit1.E, t_vec, wit2.E))

    comm_W_new = ck.fold_commitments(inst1.comm_W, inst2.comm_W, r)
    comm_E_step = ck.fold_commitments(inst1.comm_E, comm_T, r)
    comm_E_new = ck.fold_commitments(comm_E_step, inst2.comm_E, r2)

    folded_inst = RelaxedR1CSInstance(comm_W=comm_W_new, comm_E=comm_E_new, u=u_new, X=x_new)
    folded_wit = RelaxedR1CSWitness(W=w_new, E=e_new)
    return folded_inst, folded_wit, comm_T, r


def fold_verifier(
    ck: PedersenCommitment,
    inst1: RelaxedR1CSInstance,
    inst2: RelaxedR1CSInstance,
    comm_T: int,
) -> RelaxedR1CSInstance:
    """Verifier computes folded Relaxed R1CS instance in O(|X|) field ops + 3 group ops."""
    r = fiat_shamir_challenge(inst1, inst2, comm_T)
    r2 = (r * r) % P
    u_new = (inst1.u + r * inst2.u) % P
    x_new = tuple((x1 + r * x2) % P for x1, x2 in zip(inst1.X, inst2.X))
    comm_W_new = ck.fold_commitments(inst1.comm_W, inst2.comm_W, r)
    comm_E_step = ck.fold_commitments(inst1.comm_E, comm_T, r)
    comm_E_new = ck.fold_commitments(comm_E_step, inst2.comm_E, r2)
    return RelaxedR1CSInstance(comm_W=comm_W_new, comm_E=comm_E_new, u=u_new, X=x_new)


# ---------------------------------------------------------------------------
# Stateful Step Circuit: Cubic Hash / MiMC-style Iteration
#   y_{k+1} = (y_k + c_round)^3 + y_k  mod P  repeated `rounds` times
# ---------------------------------------------------------------------------

def build_cubic_step_r1cs(rounds: int = 4) -> R1CS:
    """Build an R1CS for `rounds` cubic state-transition rounds.

    Variables layout Z:
      Z[0] = u (= 1 for fresh instances)
      Z[1] = x_in  (public input)
      Z[2] = x_out (public output)
      For each round j in 0..rounds-1:
        t1_j = (s_j + c_j)^2
        t2_j = t1_j * (s_j + c_j)   [= (s_j + c_j)^3]
        s_{j+1} = t2_j + s_j        (last round equals x_out)
    Each round uses 2 multiplication constraints (2*rounds total).
    Private witness W has 3*rounds - 1 variables: (t1_j, t2_j, s_{j+1} for j < rounds-1).
    """
    num_io = 2
    # Indices:
    # 0: u, 1: x_in, 2: x_out
    # round j: t1_idx = 3 + 3*j, t2_idx = 4 + 3*j, s_next_idx = 5 + 3*j (if j < rounds - 1 else 2)
    num_priv = 3 * rounds - 1
    num_vars = 1 + num_io + num_priv

    A: List[SparseRow] = []
    B: List[SparseRow] = []
    C: List[SparseRow] = []

    for j in range(rounds):
        s_idx = 1 if j == 0 else (5 + 3 * (j - 1))
        t1_idx = 3 + 3 * j
        t2_idx = 4 + 3 * j
        s_next_idx = 2 if j == rounds - 1 else (5 + 3 * j)
        c_j = (j + 1) * 7 + 3  # deterministic round constant

        # Constraint 1: (s_j + c_j * u) * (s_j + c_j * u) = t1_j
        A.append([(s_idx, 1), (0, c_j)])
        B.append([(s_idx, 1), (0, c_j)])
        C.append([(t1_idx, 1)])

        # Constraint 2: t1_j * (s_j + c_j * u) = s_{j+1} - s_j  (wait: t2_j = t1_j*(s_j+c_j), s_next = t2_j + s_j)
        # We can enforce t1_j * (s_j + c_j * u) = t2_j AND (t2_j + s_j) * u = s_next
        # That's 3 constraints per round (cleanly uses t2_idx!).
        A.append([(t1_idx, 1)])
        B.append([(s_idx, 1), (0, c_j)])
        C.append([(t2_idx, 1)])

        A.append([(t2_idx, 1), (s_idx, 1)])
        B.append([(0, 1)])
        C.append([(s_next_idx, 1)])

    return R1CS(
        num_constraints=len(A),
        num_vars=num_vars,
        num_io=num_io,
        A=A,
        B=B,
        C=C,
    )


def generate_step_instance(
    r1cs: R1CS,
    ck: PedersenCommitment,
    x_in: int,
    rounds: int = 4,
) -> Tuple[RelaxedR1CSInstance, RelaxedR1CSWitness, int]:
    """Execute one step of the cubic circuit and produce a fresh (u=1, E=0) instance/witness."""
    s = x_in % P
    priv: List[int] = []
    for j in range(rounds):
        c_j = (j + 1) * 7 + 3
        shifted = (s + c_j) % P
        t1 = (shifted * shifted) % P
        t2 = (t1 * shifted) % P
        s_next = (t2 + s) % P
        priv.append(t1)
        priv.append(t2)
        if j < rounds - 1:
            priv.append(s_next)
        s = s_next

    x_out = s
    w_tuple = tuple(priv)
    e_tuple = tuple([0] * r1cs.num_constraints)
    inst = RelaxedR1CSInstance(
        comm_W=ck.commit(w_tuple),
        comm_E=ck.commit(e_tuple),
        u=1,
        X=(x_in % P, x_out),
    )
    wit = RelaxedR1CSWitness(W=w_tuple, E=e_tuple)
    return inst, wit, x_out


def run_ivc_chain(steps: int, rounds_per_step: int = 4, seed_input: int = 42) -> Dict[str, object]:
    """Run an N-step Nova IVC chain, folding every step into a single running Relaxed R1CS."""
    r1cs = build_cubic_step_r1cs(rounds=rounds_per_step)
    ck = PedersenCommitment(max_len=max(r1cs.num_constraints, r1cs.num_vars))

    t0 = time.perf_counter()
    acc_inst, acc_wit, state = generate_step_instance(r1cs, ck, seed_input, rounds=rounds_per_step)
    verifier_inst = acc_inst

    folding_times_ms: List[float] = []
    for _ in range(1, steps):
        step_inst, step_wit, state = generate_step_instance(r1cs, ck, state, rounds=rounds_per_step)
        tf0 = time.perf_counter()
        acc_inst, acc_wit, comm_T, _ = fold_prover(r1cs, ck, acc_inst, acc_wit, step_inst, step_wit)
        verifier_inst = fold_verifier(ck, verifier_inst, step_inst, comm_T)
        folding_times_ms.append((time.perf_counter() - tf0) * 1000.0)
        assert verifier_inst == acc_inst, "Verifier folded instance diverged from prover!"

    total_ms = (time.perf_counter() - t0) * 1000.0
    satisfied = is_satisfied_relaxed(r1cs, ck, acc_inst, acc_wit)
    assert satisfied, "Final folded Relaxed R1CS instance failed verification!"

    return {
        "steps": steps,
        "rounds_per_step": rounds_per_step,
        "constraints_per_step": r1cs.num_constraints,
        "naive_total_constraints": steps * r1cs.num_constraints,
        "nova_final_constraints": r1cs.num_constraints,
        "final_state": state,
        "final_u": acc_inst.u,
        "satisfied": satisfied,
        "total_ms": round(total_ms, 3),
        "avg_fold_ms": round(sum(folding_times_ms) / max(len(folding_times_ms), 1), 3),
    }


def run_benchmarks() -> Dict[str, object]:
    step_counts = [4, 8, 16, 32, 64]
    scaling_rows = [run_ivc_chain(steps=n, rounds_per_step=4) for n in step_counts]

    circuit_rounds = [2, 4, 8, 16]
    circuit_rows = []
    for r in circuit_rounds:
        res = run_ivc_chain(steps=16, rounds_per_step=r)
        circuit_rows.append(res)

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Nova IVC vs Naive Per-Step Verification Constraints",
        subtitle="Final R1CS constraints checked after N steps (4 cubic rounds / step = 12 constraints)",
        x_labels=[f"N={r['steps']}" for r in scaling_rows],
        series=[
            ("Naive Unfolded R1CS", [float(r["naive_total_constraints"]) for r in scaling_rows]),
            ("Nova Folded Relaxed R1CS", [float(r["nova_final_constraints"]) for r in scaling_rows]),
        ],
        y_label="Constraints Verified",
        out_path=charts_dir / "nova_ivc_work_scaling.svg",
    )

    bar_chart(
        title="Nova Folding Time per Step vs Step-Circuit Size",
        subtitle="Average prover+verifier folding latency (ms) across 16-step IVC chains",
        labels=[f"{r['constraints_per_step']} constr" for r in circuit_rows],
        values=[float(r["avg_fold_ms"]) for r in circuit_rows],
        y_label="Avg Fold Time (ms)",
        out_path=charts_dir / "nova_folding_breakdown.svg",
    )

    return {
        "field_prime": P,
        "schnorr_modulus": Q_MOD,
        "scaling": scaling_rows,
        "circuit_sizes": circuit_rows,
    }


if __name__ == "__main__":
    summary = run_benchmarks()
    print(json.dumps(summary, indent=2))
