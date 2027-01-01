#!/usr/bin/env python3
"""PhD Module 02: Zero-Knowledge Proofs — R1CS Circuits, Fiat-Shamir Schnorr & FRI Folding.

Implements three foundational ZK proof primitives over finite fields:
1. R1CS (Rank-1 Constraint System) arithmetic circuit satisfiability checker
   for f(x) = x^3 + x + 5 == 35 (valid witness x=3 accepted, forged rejected).
2. Non-Interactive Zero-Knowledge Schnorr Proof (Fiat-Shamir Transform) over
   prime-order subgroup proving knowledge of discrete log x in g^x = y mod p.
3. FRI (Fast Reed-Solomon IOP of Proximity) split-and-fold prover and verifier
   over GF(p) with Merkle commitments to every layer and 8 queries, demonstrating
   O(log N) folding rounds and rejecting tables far from low degree.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


# ---------------------------------------------------------------------------
# 1. R1CS Arithmetic Circuit Satisfiability (x^3 + x + 5 = out)
# ---------------------------------------------------------------------------

def verify_r1cs_cubic(x: int, out: int) -> Tuple[bool, List[int]]:
    """Verify R1CS constraints (A*w) o (B*w) = (C*w) for x^3 + x + 5 = out.
    Witness vector w = [1, x, out, sym_1, y, sym_2] where:
      sym_1 = x * x
      y     = sym_1 * x
      sym_2 = y + x
      out   = sym_2 + 5
    """
    sym_1 = x * x
    y = sym_1 * x
    sym_2 = y + x
    w = [1, x, out, sym_1, y, sym_2]

    A = [
        [0, 1, 0, 0, 0, 0],  # x
        [0, 0, 0, 1, 0, 0],  # sym_1
        [0, 1, 0, 0, 1, 0],  # x + y
        [5, 0, 0, 0, 0, 1],  # 5 + sym_2
    ]
    B = [
        [0, 1, 0, 0, 0, 0],  # x
        [0, 1, 0, 0, 0, 0],  # x
        [1, 0, 0, 0, 0, 0],  # 1
        [1, 0, 0, 0, 0, 0],  # 1
    ]
    C = [
        [0, 0, 0, 1, 0, 0],  # sym_1
        [0, 0, 0, 0, 1, 0],  # y
        [0, 0, 0, 0, 0, 1],  # sym_2
        [0, 0, 1, 0, 0, 0],  # out
    ]
    for ra, rb, rc in zip(A, B, C):
        lhs = sum(a * wi for a, wi in zip(ra, w)) * sum(b * wi for b, wi in zip(rb, w))
        rhs = sum(c * wi for c, wi in zip(rc, w))
        if lhs != rhs:
            return False, w
    return True, w


# ---------------------------------------------------------------------------
# 2. Non-Interactive Zero-Knowledge Schnorr Proof (Fiat-Shamir)
# ---------------------------------------------------------------------------

# Verified prime-order subgroup: q = 1000000007 (prime), p = 44*q + 1 = 44000000309 (prime)
ZK_Q = 1000000007
ZK_P = 44 * ZK_Q + 1  # 44000000309 (prime)
ZK_G = pow(2, 44, ZK_P)  # generator of exact prime order ZK_Q


def _fiat_shamir_challenge(g: int, y: int, r_commit: int, msg: bytes) -> int:
    h = hashlib.sha256(f"{g}|{y}|{r_commit}|".encode() + msg).digest()
    return int.from_bytes(h, "big") % ZK_Q


def schnorr_prove(secret_x: int, nonce_k: int, msg: bytes = b"zk-demo") -> Tuple[int, int, int]:
    y = pow(ZK_G, secret_x, ZK_P)
    r_commit = pow(ZK_G, nonce_k, ZK_P)
    c = _fiat_shamir_challenge(ZK_G, y, r_commit, msg)
    s = (nonce_k + c * secret_x) % ZK_Q
    return y, r_commit, s


def schnorr_verify(y: int, r_commit: int, s: int, msg: bytes = b"zk-demo") -> bool:
    c = _fiat_shamir_challenge(ZK_G, y, r_commit, msg)
    lhs = pow(ZK_G, s, ZK_P)
    rhs = (r_commit * pow(y, c, ZK_P)) % ZK_P
    return lhs == rhs


# ---------------------------------------------------------------------------
# 3. FRI (Fast Reed-Solomon IOP of Proximity) Folding over GF(p)
# ---------------------------------------------------------------------------

FRI_P = 65537  # Fermat prime F4 = 2^16 + 1 (supports 2^16-th roots of unity!)
FRI_GEN = 3    # primitive root mod 65537
FRI_QUERIES = 8


def fri_domain(n: int) -> List[int]:
    """Return multiplicative subgroup of size n (power of 2) in GF(65537)."""
    assert (n & (n - 1)) == 0 and n <= 65536
    omega = pow(FRI_GEN, (FRI_P - 1) // n, FRI_P)
    return [pow(omega, i, FRI_P) for i in range(n)]


def eval_poly(coeffs: List[int], domain: List[int]) -> List[int]:
    out = []
    for x in domain:
        acc = 0
        for c in reversed(coeffs):
            acc = (acc * x + c) % FRI_P
        out.append(acc)
    return out


def fri_fold_layer(evals: List[int], domain: List[int], beta: int) -> Tuple[List[int], List[int]]:
    """Split-and-fold: f_next(x^2) = (f(x)+f(-x))/2 + beta * (f(x)-f(-x))/(2x)."""
    half = len(evals) // 2
    inv2 = (FRI_P + 1) // 2
    next_evals: List[int] = []
    next_dom: List[int] = []
    for i in range(half):
        fx = evals[i]
        f_neg_x = evals[i + half]
        x = domain[i]
        even = ((fx + f_neg_x) * inv2) % FRI_P
        odd = ((fx - f_neg_x) * inv2 * pow(x, FRI_P - 2, FRI_P)) % FRI_P
        next_evals.append((even + beta * odd) % FRI_P)
        next_dom.append((x * x) % FRI_P)
    return next_evals, next_dom


class MerkleTree:
    """SHA-256 Merkle tree whose leaf i commits to the pair (f(x_i), f(-x_i))."""

    def __init__(self, evals: List[int]) -> None:
        half = len(evals) // 2
        self.levels = [[_leaf_hash(evals[i], evals[i + half]) for i in range(half)]]
        while len(self.levels[-1]) > 1:
            below = self.levels[-1]
            self.levels.append([_node_hash(below[i], below[i + 1]) for i in range(0, len(below), 2)])

    @property
    def root(self) -> bytes:
        return self.levels[-1][0]

    def path(self, index: int) -> List[bytes]:
        siblings = []
        for level in self.levels[:-1]:
            siblings.append(level[index ^ 1])
            index >>= 1
        return siblings


def _leaf_hash(fx: int, f_neg_x: int) -> bytes:
    return hashlib.sha256(b"leaf" + fx.to_bytes(4, "big") + f_neg_x.to_bytes(4, "big")).digest()


def _node_hash(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(b"node" + left + right).digest()


def _merkle_root_from_path(leaf: bytes, index: int, path: List[bytes]) -> bytes:
    node = leaf
    for sibling in path:
        node = _node_hash(sibling, node) if index & 1 else _node_hash(node, sibling)
        index >>= 1
    return node


@dataclass(frozen=True)
class FRIProof:
    roots: List[bytes]  # one Merkle root per folded layer
    final_layer: List[int]  # evaluations left after the last fold, sent in the clear
    queries: List[List[Tuple[int, int, List[bytes]]]]  # per query and layer: f(x), f(-x), path

    def size_bytes(self) -> int:
        """32 bytes per hash and 4 bytes per field element."""
        size = 32 * len(self.roots) + 4 * len(self.final_layer)
        return size + sum(8 + 32 * len(path) for query in self.queries for _, _, path in query)


def _fri_rounds(target_deg: int) -> int:
    """Folds that turn a polynomial with at most target_deg coefficients into a constant."""
    return (target_deg - 1).bit_length()


def _fri_start(n: int, target_deg: int) -> bytes:
    return hashlib.sha256(f"fri|{n}|{target_deg}".encode()).digest()


def _fri_beta(state: bytes, root: bytes) -> Tuple[bytes, int]:
    state = hashlib.sha256(state + root).digest()
    return state, int.from_bytes(state, "big") % FRI_P


def _fri_query_positions(state: bytes, final_layer: List[int], half: int, count: int) -> List[int]:
    seed = hashlib.sha256(state + b"".join(v.to_bytes(4, "big") for v in final_layer)).digest()
    return [
        int.from_bytes(hashlib.sha256(seed + q.to_bytes(4, "big")).digest(), "big") % half for q in range(count)
    ]


def fri_prove(evals: List[int], domain: List[int], target_deg: int) -> FRIProof:
    """Commit to every layer, fold with Fiat-Shamir challenges and open FRI_QUERIES positions."""
    rounds = _fri_rounds(target_deg)
    if len(evals) < 2 << rounds:
        raise ValueError("The domain must be at least twice as large as the degree bound")
    state = _fri_start(len(evals), target_deg)
    layers: List[List[int]] = []
    trees: List[MerkleTree] = []
    cur_e, cur_d = list(evals), list(domain)
    for _ in range(rounds):
        tree = MerkleTree(cur_e)
        layers.append(cur_e)
        trees.append(tree)
        state, beta = _fri_beta(state, tree.root)
        cur_e, cur_d = fri_fold_layer(cur_e, cur_d, beta)
    queries = []
    for pos in _fri_query_positions(state, cur_e, len(evals) // 2, FRI_QUERIES):
        opened = []
        for layer, tree in zip(layers, trees):
            half = len(layer) // 2
            pos %= half
            opened.append((layer[pos], layer[pos + half], tree.path(pos)))
        queries.append(opened)
    return FRIProof([t.root for t in trees], cur_e, queries)


def fri_verify(proof: FRIProof, n: int, target_deg: int) -> bool:
    """Check a proof that a committed table of n values is close to degree < target_deg."""
    rounds = _fri_rounds(target_deg)
    final = proof.final_layer
    if len(proof.roots) != rounds or len(proof.queries) != FRI_QUERIES or len(final) != n >> rounds:
        return False
    if len(final) < 2 or any(not 0 <= v < FRI_P for v in final) or len(set(final)) != 1:
        return False
    state = _fri_start(n, target_deg)
    betas = []
    for root in proof.roots:
        state, beta = _fri_beta(state, root)
        betas.append(beta)
    omega = pow(FRI_GEN, (FRI_P - 1) // n, FRI_P)
    inv2 = (FRI_P + 1) // 2
    for start, opened in zip(_fri_query_positions(state, final, n // 2, FRI_QUERIES), proof.queries):
        if len(opened) != rounds:
            return False
        folded: Optional[int] = None  # value the previous layer predicts at position pos
        pos, size = start, n
        for lvl, ((fx, f_neg_x, path), root, beta) in enumerate(zip(opened, proof.roots, betas)):
            half = size // 2
            if not (0 <= fx < FRI_P and 0 <= f_neg_x < FRI_P) or 1 << len(path) != half:
                return False
            if folded is not None and folded != (fx if pos < half else f_neg_x):
                return False
            pos %= half
            if _merkle_root_from_path(_leaf_hash(fx, f_neg_x), pos, path) != root:
                return False
            x_inv = pow(omega, -(pos << lvl), FRI_P)
            even = (fx + f_neg_x) * inv2
            odd = (fx - f_neg_x) * inv2 * x_inv
            folded = (even + beta * odd) % FRI_P
            size = half
        if folded is not None and folded != final[pos]:
            return False
    return True


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    r1cs_ok, _ = verify_r1cs_cubic(3, 35)
    r1cs_bad, _ = verify_r1cs_cubic(4, 35)

    y, r_c, s = schnorr_prove(secret_x=123456789, nonce_k=987654321)
    sch_ok = schnorr_verify(y, r_c, s)
    sch_bad = schnorr_verify(y, r_c, (s + 1) % ZK_Q)

    # FRI low-degree acceptance vs high-degree forgery rejection + proof size scaling
    degs = [8, 16, 32, 64, 128]
    proof_kbs = []
    fri_low_ok = True
    fri_high_rejected = True
    for deg in degs:
        dom = fri_domain(deg * 4)  # blowup factor 4
        low_evals = eval_poly([i + 1 for i in range(deg)], dom)
        proof = fri_prove(low_evals, dom, target_deg=deg)
        fri_low_ok = fri_low_ok and fri_verify(proof, len(dom), deg)
        proof_kbs.append(round(proof.size_bytes() / 1024.0, 2))
        if deg == 16:
            forged = list(low_evals)
            forged[0] = (forged[0] + 1) % FRI_P  # breaks low-degree Reed-Solomon codeword
            fri_high_rejected = not fri_verify(fri_prove(forged, dom, deg), len(dom), deg)

    line_chart(
        title="FRI Low-Degree Proof Size Scaling (O(log^2 N), Blowup = 4x)",
        subtitle="Polylogarithmic STARK/FRI proof size over GF(65537) across polynomial degrees 8..128",
        x_labels=[f"d={d}" for d in degs],
        series=[("FRI Proof Size (KiB)", proof_kbs)],
        y_label="Proof Size (KiB)",
        out_path=out_dir / "fri_proof_size_scaling.svg",
    )

    bar_chart(
        title="ZK Soundness Verification Matrix (1 = Accepted, 0 = Rejected)",
        subtitle="Valid R1CS / Schnorr / FRI witnesses pass; tampered witnesses and forged codewords fail",
        labels=["R1CS Valid", "R1CS Bad", "Schnorr Valid", "Schnorr Bad", "FRI Low-Deg", "FRI Forged"],
        values=[float(r1cs_ok), float(r1cs_bad), float(sch_ok), float(sch_bad), float(fri_low_ok), float(not fri_high_rejected)],
        y_label="Verification Result",
        out_path=out_dir / "zk_soundness_checks.svg",
        colors=["#34d399", "#f43f5e", "#34d399", "#f43f5e", "#34d399", "#f43f5e"],
    )

    return {
        "r1cs_valid": r1cs_ok,
        "r1cs_bad_rejected": not r1cs_bad,
        "schnorr_valid": sch_ok,
        "schnorr_bad_rejected": not sch_bad,
        "fri_low_degree_accepted": fri_low_ok,
        "fri_forged_rejected": fri_high_rejected,
        "fri_proof_kib_by_deg": dict(zip(degs, proof_kbs)),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
