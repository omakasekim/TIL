#!/usr/bin/env python3
"""WHIR: Reed-Solomon Proximity Testing with Sumcheck Folding vs. FRI.

Implements from scratch using only Python's standard library:
1. Smooth prime field F_p (p = 65537, 2^16 | p - 1) and Reed-Solomon (RS)
   encoding of low-degree polynomials over multiplicative domains D_0 of size N.
2. Merkle tree commitment & authentication path verification using SHA-256.
3. The WHIR proof of proximity, made non-interactive with Fiat-Shamir:
   - Each round folds 2^k values into one while the domain only halves, so the code
     rate falls by 2^(k-1) per round and later rounds need fewer queries.
   - The fold is bound to the next oracle by one out-of-domain value and the queried
     values, all carried as one linear constraint that the next round's sumcheck proves.
   - The verifier opens random cosets with Merkle proofs and checks the final
     polynomial and the last constraint directly.
4. Soundness rejection test on corrupted codewords, and a model that compares the
   query counts and proof sizes of WHIR and FRI under the same (Johnson) bound.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

P = 65537  # Fermat prime: P - 1 = 2^16
GEN = 3    # Primitive root mod 65537


def primitive_root_of_unity(n: int) -> int:
    assert (P - 1) % n == 0
    return pow(GEN, (P - 1) // n, P)


def poly_eval(coeffs: Sequence[int], x: int) -> int:
    acc = 0
    for c in reversed(coeffs):
        acc = (acc * x + c) % P
    return acc


def rs_encode(coeffs: Sequence[int], domain: Sequence[int]) -> List[int]:
    return [poly_eval(coeffs, x) for x in domain]


def make_domain(n: int, coset_shift: int = 1) -> List[int]:
    w = primitive_root_of_unity(n)
    out = []
    cur = coset_shift % P
    for _ in range(n):
        out.append(cur)
        cur = (cur * w) % P
    return out


# --- Merkle Tree (SHA-256) ---


def _leaf_hash(values: Sequence[int]) -> bytes:
    return hashlib.sha256(b"leaf" + b"".join(v.to_bytes(4, "big") for v in values)).digest()


def _node_hash(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(b"node" + left + right).digest()


class MerkleTree:
    """Commits to a power-of-two list of leaves, each a short list of field elements."""

    def __init__(self, leaves: Sequence[Sequence[int]]) -> None:
        n = len(leaves)
        assert n >= 1 and (n & (n - 1)) == 0
        self.levels: List[List[bytes]] = [[_leaf_hash(v) for v in leaves]]
        while len(self.levels[-1]) > 1:
            cur = self.levels[-1]
            self.levels.append([_node_hash(cur[i], cur[i + 1]) for i in range(0, len(cur), 2)])

    @property
    def root(self) -> bytes:
        return self.levels[-1][0]

    def open(self, idx: int) -> List[bytes]:
        return [lvl[(idx >> h) ^ 1] for h, lvl in enumerate(self.levels[:-1])]

    @staticmethod
    def verify(root: bytes, idx: int, leaf: Sequence[int], path: Sequence[bytes]) -> bool:
        h = _leaf_hash(leaf)
        for sib in path:
            h = _node_hash(sib, h) if idx & 1 else _node_hash(h, sib)
            idx >>= 1
        return h == root


# --- Fiat-Shamir transcript ---


class Transcript:
    def __init__(self, label: str) -> None:
        self.state = hashlib.sha256(label.encode()).digest()

    def absorb(self, *parts: object) -> None:
        self.state = hashlib.sha256(self.state + repr(parts).encode()).digest()

    def _next(self) -> int:
        self.state = hashlib.sha256(self.state + b"squeeze").digest()
        return int.from_bytes(self.state, "big")

    def field(self) -> int:
        return self._next() % P

    def positions(self, count: int, size: int) -> List[int]:
        """Distinct query positions in increasing order."""
        return sorted({self._next() % size for _ in range(count)})


# --- Linear constraints: sum over b of f^(b) * W(b) = sigma ---
# f^ is the multilinear polynomial with the coefficients of f, so f(z) = f^(z, z^2, z^4, ...),
# and W is a sum of terms coeff * eq((z, z^2, z^4, ...), b), stored as pairs (coeff, z).


def _hypercube_values(coeffs: Sequence[int]) -> List[int]:
    """Values of f^ on {0, 1}^m (bit j of the index is variable j)."""
    vals = list(coeffs)
    step = 1
    while step < len(vals):
        for i in range(len(vals)):
            if i & step:
                vals[i] = (vals[i] + vals[i ^ step]) % P
        step *= 2
    return vals


def _weight_values(terms: Sequence[Tuple[int, int]], num_vars: int) -> List[int]:
    """Values of W on {0, 1}^m."""
    total = [0] * (1 << num_vars)
    for coeff, z in terms:
        table = [coeff]
        for _ in range(num_vars):
            # The next variable is the next higher index bit
            table = [v * (1 - z) % P for v in table] + [v * z % P for v in table]
            z = z * z % P
        total = [(a + b) % P for a, b in zip(total, table)]
    return total


def _bind_terms(terms: Sequence[Tuple[int, int]], alpha: int) -> List[Tuple[int, int]]:
    """Fix the first variable of W to alpha."""
    return [(c * (alpha * z + (1 - alpha) * (1 - z)) % P, z * z % P) for c, z in terms]


def _quadratic_at(h: Sequence[int], x: int) -> int:
    """Value at x of the polynomial of degree <= 2 with values h[0], h[1], h[2] at 0, 1, 2."""
    inv2 = (P + 1) // 2
    return (h[0] * (x - 1) * (x - 2) * inv2 - h[1] * x * (x - 2) + h[2] * x * (x - 1) * inv2) % P


# --- WHIR prover & verifier ---


@dataclass
class WhirRound:
    root: bytes  # commitment to this round's oracle
    sumcheck: List[Tuple[int, int, int]]  # k round polynomials, values at 0, 1, 2
    ood_eval: Optional[int]  # value of the folded polynomial at the out-of-domain point
    openings: List[Tuple[List[int], List[bytes]]]  # queried cosets with Merkle paths


@dataclass
class WhirProof:
    rounds: List[WhirRound]
    final_coeffs: List[int]

    def size_bytes(self) -> int:
        """32 bytes per hash and 4 bytes per field element."""
        size = 4 * len(self.final_coeffs)
        for rnd in self.rounds:
            size += 32 + 12 * len(rnd.sumcheck) + (4 if rnd.ood_eval is not None else 0)
            size += sum(4 * len(values) + 32 * len(path) for values, path in rnd.openings)
        return size


def query_count(security_bits: int, log_inv_rate: int) -> int:
    """Queries for lambda bits at rate 2^-r under the Johnson bound: each one misses a far
    word with probability sqrt(rate), so ceil(lambda / (r / 2)) are needed."""
    return -(-2 * security_bits // log_inv_rate)


def _plan(domain_size: int, degree_bound: int, fold_vars: int) -> Tuple[int, int, int]:
    """Return (log2 domain size, log2 degree bound, number of rounds)."""
    log_n, num_vars = domain_size.bit_length() - 1, degree_bound.bit_length() - 1
    if domain_size != 1 << log_n or degree_bound != 1 << num_vars:
        raise ValueError("Domain size and degree bound must be powers of two")
    if not 1 <= fold_vars <= num_vars < log_n:
        raise ValueError("Need 1 <= fold_vars <= log2(degree bound) < log2(domain size)")
    return log_n, num_vars, num_vars // fold_vars


def _fold_coset(values: Sequence[int], points: Sequence[int], alphas: Sequence[int]) -> int:
    """Fold a coset of 2^k values, one challenge per halving:
    f'(x^2) = (f(x)+f(-x))/2 + alpha * (f(x)-f(-x))/(2x)."""
    vals, xs = list(values), list(points)
    inv2 = (P + 1) // 2
    for alpha in alphas:
        half = len(vals) // 2
        vals = [
            ((vals[j] + vals[j + half]) + alpha * (vals[j] - vals[j + half]) * pow(xs[j], -1, P)) * inv2 % P
            for j in range(half)
        ]
        xs = [x * x % P for x in xs[:half]]
    return vals[0]


def _coset(items: Sequence[int], idx: int, fold_vars: int) -> List[int]:
    """Entries of the coset x * <2^k-th roots of unity> with x at position idx."""
    return list(items[idx :: len(items) >> fold_vars])


def whir_prove(
    coeffs: Sequence[int],
    domain: Sequence[int],
    security_bits: int,
    fold_vars: int = 2,
    first_oracle: Optional[Sequence[int]] = None,
) -> WhirProof:
    """Prove that the committed table is close to the encoding of `coeffs`.

    `first_oracle` replaces the table that is committed first; a dishonest prover uses it to
    commit to something else than the encoding.
    """
    log_n, num_vars, num_rounds = _plan(len(domain), len(coeffs), fold_vars)
    transcript = Transcript(f"whir:{domain[0]}:{log_n}:{num_vars}:{fold_vars}:{security_bits}")
    poly = [c % P for c in coeffs]
    dom = list(domain)
    oracle = list(first_oracle) if first_oracle is not None else rs_encode(poly, dom)
    tree = MerkleTree([_coset(oracle, i, fold_vars) for i in range(len(oracle) >> fold_vars)])
    transcript.absorb(tree.root)
    terms: List[Tuple[int, int]] = []
    rounds: List[WhirRound] = []

    for rnd in range(num_rounds):
        f_vals = _hypercube_values(poly)
        w_vals = _weight_values(terms, num_vars)
        sumcheck: List[Tuple[int, int, int]] = []
        for _ in range(fold_vars):
            h = tuple(
                sum(
                    (f_vals[i] + x * (f_vals[i + 1] - f_vals[i])) * (w_vals[i] + x * (w_vals[i + 1] - w_vals[i]))
                    for i in range(0, len(f_vals), 2)
                )
                % P
                for x in range(3)
            )
            sumcheck.append((h[0], h[1], h[2]))
            transcript.absorb(h)
            alpha = transcript.field()
            f_vals = [(f_vals[i] + alpha * (f_vals[i + 1] - f_vals[i])) % P for i in range(0, len(f_vals), 2)]
            w_vals = [(w_vals[i] + alpha * (w_vals[i + 1] - w_vals[i])) % P for i in range(0, len(w_vals), 2)]
            poly = [(poly[i] + alpha * poly[i + 1]) % P for i in range(0, len(poly), 2)]
            terms = _bind_terms(terms, alpha)
        num_vars -= fold_vars
        queries = query_count(security_bits, log_n - num_vars - fold_vars)
        log_n -= 1

        next_dom = [x * x % P for x in dom[: len(dom) // 2]]
        next_oracle, next_tree, ood_eval = oracle, tree, None
        if rnd < num_rounds - 1:
            next_oracle = rs_encode(poly, next_dom)
            next_tree = MerkleTree([_coset(next_oracle, i, fold_vars) for i in range(len(next_oracle) >> fold_vars)])
            transcript.absorb(next_tree.root)
            ood_point = transcript.field()
            ood_eval = poly_eval(poly, ood_point)
            transcript.absorb(ood_eval)
            terms.append((1, ood_point))
        else:
            transcript.absorb(poly)
        positions = transcript.positions(queries, len(dom) >> fold_vars)
        gamma = transcript.field()
        openings = [(_coset(oracle, i, fold_vars), tree.open(i)) for i in positions]
        weight = 1
        for i in positions:
            weight = weight * gamma % P
            terms.append((weight, pow(dom[i], 1 << fold_vars, P)))
        rounds.append(WhirRound(tree.root, sumcheck, ood_eval, openings))
        oracle, tree, dom = next_oracle, next_tree, next_dom

    return WhirProof(rounds, poly)


def whir_verify(
    proof: WhirProof, domain: Sequence[int], degree_bound: int, security_bits: int, fold_vars: int = 2
) -> bool:
    """Check that the table behind proof.rounds[0].root is close to a polynomial of degree
    < degree_bound on `domain`. All challenges and query positions are derived here."""
    log_n, num_vars, num_rounds = _plan(len(domain), degree_bound, fold_vars)
    if len(proof.rounds) != num_rounds or len(proof.final_coeffs) != 1 << (num_vars - num_rounds * fold_vars):
        return False
    transcript = Transcript(f"whir:{domain[0]}:{log_n}:{num_vars}:{fold_vars}:{security_bits}")
    transcript.absorb(proof.rounds[0].root)
    dom = list(domain)
    sigma = 0
    terms: List[Tuple[int, int]] = []

    for rnd_idx, rnd in enumerate(proof.rounds):
        if len(rnd.sumcheck) != fold_vars:
            return False
        alphas: List[int] = []
        for h in rnd.sumcheck:
            if (h[0] + h[1] - sigma) % P != 0:
                return False
            transcript.absorb(tuple(h))
            alpha = transcript.field()
            sigma = _quadratic_at(h, alpha)
            terms = _bind_terms(terms, alpha)
            alphas.append(alpha)
        num_vars -= fold_vars
        queries = query_count(security_bits, log_n - num_vars - fold_vars)
        log_n -= 1

        last = rnd_idx == num_rounds - 1
        if last:
            transcript.absorb(list(proof.final_coeffs))
        else:
            if rnd.ood_eval is None:
                return False
            transcript.absorb(proof.rounds[rnd_idx + 1].root)
            ood_point = transcript.field()
            transcript.absorb(rnd.ood_eval)
            terms.append((1, ood_point))
            sigma = (sigma + rnd.ood_eval) % P
        size = len(dom) >> fold_vars
        positions = transcript.positions(queries, size)
        gamma = transcript.field()
        if len(rnd.openings) != len(positions):
            return False
        weight = 1
        for i, (values, path) in zip(positions, rnd.openings):
            if len(values) != 1 << fold_vars or 1 << len(path) != size or any(not 0 <= v < P for v in values):
                return False
            if not MerkleTree.verify(rnd.root, i, values, path):
                return False
            folded = _fold_coset(values, _coset(dom, i, fold_vars), alphas)
            point = pow(dom[i], 1 << fold_vars, P)
            if last:
                if folded != poly_eval(proof.final_coeffs, point):
                    return False
            else:
                weight = weight * gamma % P
                terms.append((weight, point))
                sigma = (sigma + weight * folded) % P
        dom = [x * x % P for x in dom[: len(dom) // 2]]

    f_vals = _hypercube_values([c % P for c in proof.final_coeffs])
    w_vals = _weight_values(terms, num_vars)
    return sum(f * w for f, w in zip(f_vals, w_vals)) % P == sigma


# --- Model for real parameters ---

MODEL_FOLD_VARS = 4  # both protocols fold 16 values per query
MODEL_ELEMENT_BYTES = 16  # 128-bit field
MODEL_HASH_BYTES = 32


def query_schedule(security_bits: int, log_n: int, log_inv_rate: int, whir: bool) -> List[Tuple[int, int]]:
    """(log2 domain size, queries) per round for a code of rate 2^-log_inv_rate.

    FRI shrinks domain and degree alike, so the rate and the query count never change. WHIR
    halves the domain while the degree falls by 16, so the rate falls by 8 per round.
    """
    schedule = []
    for _ in range((log_n - log_inv_rate) // MODEL_FOLD_VARS):
        schedule.append((log_n, query_count(security_bits, log_inv_rate)))
        if whir:
            log_n -= 1
            log_inv_rate += MODEL_FOLD_VARS - 1
        else:
            log_n -= MODEL_FOLD_VARS
    return schedule


def model_opening_bytes(schedule: Sequence[Tuple[int, int]]) -> int:
    """Bytes of all opened cosets and Merkle paths, without sharing of path nodes."""
    leaf = MODEL_ELEMENT_BYTES << MODEL_FOLD_VARS
    return sum(q * (leaf + MODEL_HASH_BYTES * (log_n - MODEL_FOLD_VARS)) for log_n, q in schedule)


POC_DEGREE = 64
POC_SECURITY_BITS = 16  # the field has 16 bits, so more would mean nothing here


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    rate_rows: List[Dict[str, object]] = []

    for log_inv_rate in (1, 2, 3):
        n = POC_DEGREE << log_inv_rate
        dom = make_domain(n, coset_shift=5)
        coeffs = [rng.randrange(P) for _ in range(POC_DEGREE)]

        t0 = time.perf_counter()
        proof = whir_prove(coeffs, dom, POC_SECURITY_BITS)
        prove_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        ok = whir_verify(proof, dom, POC_DEGREE, POC_SECURITY_BITS)
        verify_ms = (time.perf_counter() - t0) * 1000.0
        assert ok

        # Commit to a table that differs from the codeword in 25% of all positions
        corrupted = [(v + 13) % P if i % 4 == 0 else v for i, v in enumerate(rs_encode(coeffs, dom))]
        bad_proof = whir_prove(coeffs, dom, POC_SECURITY_BITS, first_oracle=corrupted)
        bad_ok = whir_verify(bad_proof, dom, POC_DEGREE, POC_SECURITY_BITS)
        assert not bad_ok

        whir = query_schedule(100, 20, log_inv_rate, whir=True)
        fri = query_schedule(100, 20, log_inv_rate, whir=False)
        whir_kb, fri_kb = model_opening_bytes(whir) / 1024.0, model_opening_bytes(fri) / 1024.0
        rate_rows.append(
            {
                "rate": f"1/{1 << log_inv_rate}",
                "domain_n": n,
                "poc_queries_per_round": [len(r.openings) for r in proof.rounds],
                "poc_proof_bytes": proof.size_bytes(),
                "whir_queries_100b": [q for _, q in whir],
                "fri_queries_100b": [q for _, q in fri],
                "whir_proof_kb_2p20": round(whir_kb, 1),
                "fri_proof_kb_2p20": round(fri_kb, 1),
                "size_ratio": round(fri_kb / whir_kb, 2),
                "prove_ms": round(prove_ms, 2),
                "verify_ms": round(verify_ms, 2),
                "valid_accepted": ok,
                "corrupted_rejected": not bad_ok,
            }
        )

    # Domain and degree bound per round for the last proof of concept (rate 1/8)
    domain_sizes = [n >> i for i in range(len(proof.rounds))]
    degree_bounds = [POC_DEGREE >> (2 * i) for i in range(len(proof.rounds))]

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="WHIR vs. FRI Total Query Count (100-bit, Johnson Bound)",
        subtitle="Model for an initial domain of 2^20, folding 16 values per query, all rounds added up",
        categories=[str(r["rate"]) for r in rate_rows],
        series=[
            ("WHIR Queries", [float(sum(r["whir_queries_100b"])) for r in rate_rows]),
            ("FRI Queries", [float(sum(r["fri_queries_100b"])) for r in rate_rows]),
        ],
        y_label="Queries",
        out_path=charts_dir / "whir_vs_fri_queries.svg",
    )

    line_chart(
        title="WHIR Domain Size and Degree Bound Across Folding Rounds",
        subtitle="The domain halves while the degree bound falls by 4, so the rate drops from 1/8 to 1/32",
        x_labels=[f"Round {i}" for i in range(len(domain_sizes))],
        series=[
            ("Domain Size |D_i|", [float(v) for v in domain_sizes]),
            ("Degree Bound", [float(v) for v in degree_bounds]),
        ],
        y_label="Size",
        out_path=charts_dir / "whir_folding_rounds.svg",
    )

    return {
        "field_p": P,
        "rate_comparison": rate_rows,
        "round_domain_sizes": domain_sizes,
        "round_degree_bounds": degree_bounds,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
