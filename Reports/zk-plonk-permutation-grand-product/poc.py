#!/usr/bin/env python3
"""PhD Year 2: PLONK Arithmetization & Permutation Grand-Product Argument.

Implements a PLONKish constraint system over a 2-adic prime field F_P:
- Multiplicative evaluation domain H = {1, omega, ..., omega^{n-1}}
- PLONK gate equation: qL*a + qR*b + qO*c + qM*a*b + qC = 0
- Copy-constraint permutation sigma across 3 wire columns using cosets H, k1*H, k2*H
- Grand-product accumulator Z(omega^i) verifying wire equality cycles via
  Z(omega^0) = 1 and Z(omega^n) = 1 under Fiat-Shamir challenges (beta, gamma)
- Row-by-row verifier that reads the witness: polynomial commitments and the quotient
  by Z_H(X) = X^n - 1, which make the full protocol succinct, are not modelled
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

# 2-adic prime: P = 7 * 2^20 + 1 = 7_340_033 (primitive root g = 3)
P = 7_340_033
PRIMITIVE_ROOT = 3
# H, K1*H and K2*H must be disjoint for every domain up to n = 2^20, which means that none of
# K1, K2 and K2/K1 is a 2^20-th root of unity (5 is one, and so is 7/3).
K1 = 4  # coset shift for wire b
K2 = 7  # coset shift for wire c


def inv_mod(x: int) -> int:
    return pow(x % P, P - 2, P)


def get_root_of_unity(n: int) -> int:
    """Return a primitive n-th root of unity in F_P where n is a power of 2."""
    if n <= 0 or (n & (n - 1)) != 0:
        raise ValueError("Domain size n must be a power of 2")
    if (P - 1) % n != 0:
        raise ValueError(f"n={n} does not divide P-1")
    return pow(PRIMITIVE_ROOT, (P - 1) // n, P)


@dataclass(frozen=True)
class GateSelectors:
    qL: int
    qR: int
    qO: int
    qM: int
    qC: int


@dataclass
class PlonkCircuit:
    n: int  # power of 2
    selectors: List[GateSelectors]
    # Copy constraints: equivalence classes of (col_idx in {0,1,2}, row_idx in 0..n-1)
    copy_cycles: List[List[Tuple[int, int]]]

    def build_domain(self) -> Tuple[int, List[int]]:
        omega = get_root_of_unity(self.n)
        domain = [1] * self.n
        for i in range(1, self.n):
            domain[i] = (domain[i - 1] * omega) % P
        return omega, domain

    def build_permutation_tags(self, domain: Sequence[int]) -> Tuple[List[List[int]], List[List[int]]]:
        """Build identity tags id[col][row] and permuted tags sigma[col][row]."""
        cosets = [1, K1, K2]
        id_tags = [[(cosets[c] * domain[r]) % P for r in range(self.n)] for c in range(3)]
        sigma_tags = [row[:] for row in id_tags]

        for cycle in self.copy_cycles:
            if len(cycle) <= 1:
                continue
            for idx, (c_cur, r_cur) in enumerate(cycle):
                c_nxt, r_nxt = cycle[(idx + 1) % len(cycle)]
                sigma_tags[c_cur][r_cur] = id_tags[c_nxt][r_nxt]
        return id_tags, sigma_tags


@dataclass
class PlonkWitness:
    a: List[int]
    b: List[int]
    c: List[int]


@dataclass
class PlonkProof:
    beta: int
    gamma: int
    z_evals: List[int]  # Z(omega^0), ..., Z(omega^{n-1})
    z_wrap: int  # Z(omega^n), must equal 1
    gate_violations: int
    perm_ops: int


def derive_challenges(witness: PlonkWitness) -> Tuple[int, int]:
    h = hashlib.sha256(b"plonk-perm")
    for col in (witness.a, witness.b, witness.c):
        for v in col:
            h.update(str(v % P).encode() + b",")
    d1 = hashlib.sha256(h.digest() + b"beta").digest()
    d2 = hashlib.sha256(h.digest() + b"gamma").digest()
    beta = (int.from_bytes(d1, "big") % (P - 2)) + 2
    gamma = (int.from_bytes(d2, "big") % (P - 2)) + 2
    return beta, gamma


def check_gates(circuit: PlonkCircuit, wit: PlonkWitness) -> int:
    """Count gate constraint violations across all n rows."""
    violations = 0
    for i, sel in enumerate(circuit.selectors):
        ai, bi, ci = wit.a[i] % P, wit.b[i] % P, wit.c[i] % P
        val = (
            sel.qL * ai
            + sel.qR * bi
            + sel.qO * ci
            + sel.qM * ai * bi
            + sel.qC
        ) % P
        if val != 0:
            violations += 1
    return violations


def plonk_prove(circuit: PlonkCircuit, wit: PlonkWitness) -> PlonkProof:
    """Compute PLONK gate checks and permutation grand-product polynomial Z(X) over H."""
    _, domain = circuit.build_domain()
    id_tags, sigma_tags = circuit.build_permutation_tags(domain)
    beta, gamma = derive_challenges(wit)
    gate_violations = check_gates(circuit, wit)

    z_evals = [1] * circuit.n
    acc = 1
    ops = 0
    for i in range(circuit.n):
        z_evals[i] = acc
        num = (
            ((wit.a[i] + beta * id_tags[0][i] + gamma) % P)
            * ((wit.b[i] + beta * id_tags[1][i] + gamma) % P)
            % P
            * ((wit.c[i] + beta * id_tags[2][i] + gamma) % P)
            % P
        )
        den = (
            ((wit.a[i] + beta * sigma_tags[0][i] + gamma) % P)
            * ((wit.b[i] + beta * sigma_tags[1][i] + gamma) % P)
            % P
            * ((wit.c[i] + beta * sigma_tags[2][i] + gamma) % P)
            % P
        )
        acc = (acc * num % P) * inv_mod(den) % P
        ops += 13  # 6 beta muls + 4 products + 1 inv + 2 acc muls

    return PlonkProof(
        beta=beta,
        gamma=gamma,
        z_evals=z_evals,
        z_wrap=acc,
        gate_violations=gate_violations,
        perm_ops=ops,
    )


def plonk_verify(circuit: PlonkCircuit, wit: PlonkWitness, proof: PlonkProof) -> bool:
    """Verify PLONK gate identities, Z(omega^0)=1, and step-by-step grand-product transition."""
    if check_gates(circuit, wit) != 0:
        return False
    beta, gamma = derive_challenges(wit)
    if beta != proof.beta or gamma != proof.gamma:
        return False
    if len(proof.z_evals) != circuit.n or proof.z_evals[0] != 1 or proof.z_wrap != 1:
        return False

    _, domain = circuit.build_domain()
    id_tags, sigma_tags = circuit.build_permutation_tags(domain)
    for i in range(circuit.n):
        z_cur = proof.z_evals[i]
        z_nxt = proof.z_evals[i + 1] if i + 1 < circuit.n else proof.z_wrap
        lhs = (
            z_cur
            * ((wit.a[i] + beta * id_tags[0][i] + gamma) % P)
            % P
            * ((wit.b[i] + beta * id_tags[1][i] + gamma) % P)
            % P
            * ((wit.c[i] + beta * id_tags[2][i] + gamma) % P)
            % P
        )
        rhs = (
            z_nxt
            * ((wit.a[i] + beta * sigma_tags[0][i] + gamma) % P)
            % P
            * ((wit.b[i] + beta * sigma_tags[1][i] + gamma) % P)
            % P
            * ((wit.c[i] + beta * sigma_tags[2][i] + gamma) % P)
            % P
        )
        if lhs != rhs:
            return False
    return True


def build_fibonacci_circuit(n: int) -> Tuple[PlonkCircuit, PlonkWitness]:
    """Build an n-gate PLONK Fibonacci circuit (n power of 2 >= 4).

    Row 0: a0 + b0 - c0 = 0  (with a0=1, b0=1, c0=2)
    Row i: a_i = b_{i-1}, b_i = c_{i-1}, a_i + b_i - c_i = 0
    Copy constraints enforce wire continuity across consecutive rows!
    """
    selectors = [GateSelectors(qL=1, qR=1, qO=P - 1, qM=0, qC=0) for _ in range(n)]
    a = [0] * n
    b = [0] * n
    c = [0] * n
    a[0], b[0], c[0] = 1, 1, 2
    for i in range(1, n):
        a[i] = b[i - 1]
        b[i] = c[i - 1]
        c[i] = (a[i] + b[i]) % P

    # Build equivalence classes:
    # For each i in 0..n-2: c[i] == b[i+1], and if i+2 < n: c[i] == b[i+1] == a[i+2]
    cycles: List[List[Tuple[int, int]]] = []
    # b[0] == a[1]
    if n >= 2:
        cycles.append([(1, 0), (0, 1)])
    for i in range(n - 1):
        cyc = [(2, i), (1, i + 1)]
        if i + 2 < n:
            cyc.append((0, i + 2))
        cycles.append(cyc)

    return PlonkCircuit(n=n, selectors=selectors, copy_cycles=cycles), PlonkWitness(a=a, b=b, c=c)


def run_benchmarks() -> Dict[str, object]:
    domain_sizes = [8, 16, 32, 64, 128, 256]
    rows: List[Dict[str, object]] = []
    for n in domain_sizes:
        circuit, wit = build_fibonacci_circuit(n)
        t0 = time.perf_counter()
        proof = plonk_prove(circuit, wit)
        prove_ms = (time.perf_counter() - t0) * 1000.0
        t1 = time.perf_counter()
        ok = plonk_verify(circuit, wit, proof)
        verify_ms = (time.perf_counter() - t1) * 1000.0
        assert ok
        rows.append(
            {
                "domain_n": n,
                "copy_cycles": len(circuit.copy_cycles),
                "perm_ops": proof.perm_ops,
                "prove_ms": round(prove_ms, 3),
                "verify_ms": round(verify_ms, 3),
                "z_wrap": proof.z_wrap,
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="PLONK Permutation Grand-Product Prover vs Verifier Latency",
        subtitle="Execution time across 2-adic Fibonacci circuits over F_7340033",
        x_labels=[f"n={r['domain_n']}" for r in rows],
        series=[
            ("Prover (Z poly + Gates)", [float(r["prove_ms"]) for r in rows]),
            ("Verifier (Step Checks)", [float(r["verify_ms"]) for r in rows]),
        ],
        y_label="Latency (ms)",
        out_path=charts_dir / "plonk_permutation_scaling.svg",
    )

    bar_chart(
        title="PLONK Copy-Constraint Cycles by Circuit Size",
        subtitle="Number of non-trivial wire-equality permutation cycles encoded in sigma",
        labels=[f"n={r['domain_n']}" for r in rows],
        values=[float(r["copy_cycles"]) for r in rows],
        y_label="Permutation Cycles",
        out_path=charts_dir / "plonk_constraint_breakdown.svg",
    )

    return {"field_prime": P, "cosets": [1, K1, K2], "scaling": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
