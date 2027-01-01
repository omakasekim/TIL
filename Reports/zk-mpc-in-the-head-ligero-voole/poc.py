#!/usr/bin/env python3
"""MPC-in-the-Head (IKOS), Ligero Reed-Solomon & VOLE-in-the-Head.

Implements three hash-based proofs of the same statement: "I know x_i, y_i with
x_i * y_i = z_i" for public z_i over F_p (p = 2^31 - 1), each with a prover and a
verifier that sees only the proof and the z_i:
1. MPC-in-the-Head (IKOS): N-party additive sharing, every gate checked against a
   random triple, seed-tree opening of N-1 parties chosen by Fiat-Shamir.
2. Ligero: witness rows encoded with a Reed-Solomon code, one random combination of
   the rows, one of the gate polynomials, and spot-checked Merkle columns.
3. VOLE-in-the-Head (QuickSilver-style): VOLE correlations Q = M + Delta * U from a
   seed tree, all multiplication gates in a single batch check of two field elements.

MPCitH and VOLEitH run one repetition (soundness error about 1/16 and 2/16 with 16
leaves); a deployment repeats them in parallel to reach 128 bits.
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

from scripts.svg_charts import bar_chart, grouped_bar_chart

MOD = (1 << 31) - 1


SEED_BYTES = 16
HASH_BYTES = 32
ELEM_BYTES = 4


def hash_parts(label: str, *parts: object) -> bytes:
    """SHA-256 over an unambiguous encoding of the parts."""
    return hashlib.sha256(repr((label, parts)).encode()).digest()


def expand(seed: bytes, label: str, count: int) -> List[int]:
    """Expand a seed into `count` field elements (64 bits reduced mod 2^31 - 1)."""
    raw = hashlib.shake_256(label.encode() + seed).digest(8 * count)
    return [int.from_bytes(raw[i : i + 8], "big") % MOD for i in range(0, len(raw), 8)]


@dataclass
class MulGate:
    x: int
    y: int
    z: int


def make_circuit(num_gates: int, seed: int = 42) -> List[MulGate]:
    rng = random.Random(seed)
    gates = []
    for _ in range(num_gates):
        x = rng.randrange(1, MOD)
        y = rng.randrange(1, MOD)
        gates.append(MulGate(x=x, y=y, z=(x * y) % MOD))
    return gates


def public_outputs(gates: Sequence[MulGate]) -> List[int]:
    """The statement proved below: the prover knows x_i, y_i with x_i * y_i = z_i for these z_i."""
    return [g.z % MOD for g in gates]


# --- Seed tree: reveal all leaves but one with log2(N) seeds ---


def _children(node: bytes) -> Tuple[bytes, bytes]:
    return hashlib.sha256(b"L" + node).digest()[:SEED_BYTES], hashlib.sha256(b"R" + node).digest()[:SEED_BYTES]


def seed_tree_leaves(root: bytes, num_leaves: int) -> List[bytes]:
    level = [root]
    while len(level) < num_leaves:
        level = [child for node in level for child in _children(node)]
    return level


def seed_tree_open(root: bytes, num_leaves: int, hidden: int) -> List[bytes]:
    """Siblings on the path to `hidden`, top down."""
    node, siblings = root, []
    for bit in range(num_leaves.bit_length() - 2, -1, -1):
        children = _children(node)
        side = (hidden >> bit) & 1
        siblings.append(children[1 - side])
        node = children[side]
    return siblings


def seed_tree_rebuild(siblings: Sequence[bytes], num_leaves: int, hidden: int) -> List[Optional[bytes]]:
    """All leaves except `hidden`, which stays None."""
    leaves: List[Optional[bytes]] = [None] * num_leaves
    for sibling, bit in zip(siblings, range(num_leaves.bit_length() - 2, -1, -1)):
        first = ((hidden >> bit) ^ 1) << bit
        leaves[first : first + (1 << bit)] = seed_tree_leaves(sibling, 1 << bit)
    return leaves


def _commit_seed(party: int, seed: bytes) -> bytes:
    return hash_parts("leaf", party, seed)[:SEED_BYTES]


def _check_party_count(num_parties: int) -> None:
    if num_parties < 2 or num_parties & (num_parties - 1):
        raise ValueError("The number of parties must be a power of two")


# --- 1. MPC-in-the-Head (N-party additive sharing with N-1 openings) ---


@dataclass
class MPCitHProof:
    siblings: List[bytes]  # seeds of all parties but the hidden one
    hidden_commit: bytes
    corrections: List[Tuple[int, int, int]]  # per gate: offsets for x, y and c = a * b
    hidden_broadcast: List[Tuple[int, int]]  # per gate: alpha and beta of the hidden party
    final_hash: bytes  # selects the hidden party

    def size_bytes(self) -> int:
        fixed = len(self.siblings) * SEED_BYTES + SEED_BYTES + HASH_BYTES
        return fixed + ELEM_BYTES * (3 * len(self.corrections) + 2 * len(self.hidden_broadcast))


def _party_shares(
    party: int, seed: bytes, corrections: Sequence[Tuple[int, int, int]]
) -> List[Tuple[int, int, int, int, int]]:
    """Shares (x, y, a, b, c) per gate; party 0 adds the public corrections."""
    tape = expand(seed, "mpcith", 5 * len(corrections))
    shares = []
    for i, (dx, dy, dc) in enumerate(corrections):
        x, y, a, b, c = tape[5 * i : 5 * i + 5]
        if party == 0:
            x, y, c = (x + dx) % MOD, (y + dy) % MOD, (c + dc) % MOD
        shares.append((x, y, a, b, c))
    return shares


def _mpcith_check_shares(
    party: int,
    shares: Sequence[Tuple[int, int, int, int, int]],
    opened: Sequence[Tuple[int, int]],
    eps: Sequence[int],
    outputs: Sequence[int],
) -> List[int]:
    """Shares of v = eps * z - c + alpha * b + beta * a - alpha * beta = eps * (z - x*y) + (a*b - c)."""
    out = []
    for (_, _, a, b, c), (alpha, beta), e, z in zip(shares, opened, eps, outputs):
        v = alpha * b + beta * a - c
        if party == 0:
            v += e * z - alpha * beta
        out.append(v % MOD)
    return out


def prove_mpcit_h(gates: Sequence[MulGate], num_parties: int, seed: int = 7) -> MPCitHProof:
    """One repetition: every gate is checked with a random triple (a, b, c) chosen by the prover."""
    _check_party_count(num_parties)
    n = len(gates)
    outputs = public_outputs(gates)
    root = hash_parts("mpcith-root", seed)[:SEED_BYTES]
    seeds = seed_tree_leaves(root, num_parties)
    raw = [_party_shares(1, sd, [(0, 0, 0)] * n) for sd in seeds]
    corrections = []
    for i, g in enumerate(gates):
        x, y, a, b, c = (sum(r[i][k] for r in raw) % MOD for k in range(5))
        corrections.append(((g.x - x) % MOD, (g.y - y) % MOD, (a * b - c) % MOD))
    shares = [_party_shares(p, sd, corrections) for p, sd in enumerate(seeds)]
    commits = [_commit_seed(p, sd) for p, sd in enumerate(seeds)]

    first_hash = hash_parts("mpcith-1", outputs, commits, corrections)
    eps = expand(first_hash, "eps", n)
    broadcasts = [[((e * s[0] + s[2]) % MOD, (s[1] + s[3]) % MOD) for e, s in zip(eps, sh)] for sh in shares]
    opened = [(sum(b[i][0] for b in broadcasts) % MOD, sum(b[i][1] for b in broadcasts) % MOD) for i in range(n)]
    checks = [_mpcith_check_shares(p, sh, opened, eps, outputs) for p, sh in enumerate(shares)]
    final_hash = hash_parts("mpcith-2", first_hash, broadcasts, checks)
    hidden = int.from_bytes(final_hash, "big") % num_parties
    return MPCitHProof(
        seed_tree_open(root, num_parties, hidden), commits[hidden], corrections, broadcasts[hidden], final_hash
    )


def verify_mpcit_h(proof: MPCitHProof, outputs: Sequence[int], num_parties: int) -> bool:
    """Re-run all opened parties and check that the shares of every gate check sum to zero."""
    _check_party_count(num_parties)
    n = len(outputs)
    if len(proof.corrections) != n or len(proof.hidden_broadcast) != n:
        return False
    if len(proof.siblings) != num_parties.bit_length() - 1:
        return False
    hidden = int.from_bytes(proof.final_hash, "big") % num_parties
    seeds = seed_tree_rebuild(proof.siblings, num_parties, hidden)
    commits = [proof.hidden_commit if sd is None else _commit_seed(p, sd) for p, sd in enumerate(seeds)]
    first_hash = hash_parts("mpcith-1", list(outputs), commits, proof.corrections)
    eps = expand(first_hash, "eps", n)
    shares = {p: _party_shares(p, sd, proof.corrections) for p, sd in enumerate(seeds) if sd is not None}
    broadcasts = [
        [((e * s[0] + s[2]) % MOD, (s[1] + s[3]) % MOD) for e, s in zip(eps, shares[p])]
        if p in shares
        else proof.hidden_broadcast
        for p in range(num_parties)
    ]
    opened = [(sum(b[i][0] for b in broadcasts) % MOD, sum(b[i][1] for b in broadcasts) % MOD) for i in range(n)]
    known = {p: _mpcith_check_shares(p, sh, opened, eps, outputs) for p, sh in shares.items()}
    # A true statement leaves the hidden party exactly this share
    missing = [-sum(c[i] for c in known.values()) % MOD for i in range(n)]
    checks = [known.get(p, missing) for p in range(num_parties)]
    return hash_parts("mpcith-2", first_hash, broadcasts, checks) == proof.final_hash


# --- 2. Ligero: Reed-Solomon encoded matrix, two random combinations, spot-checked columns ---

LIGERO_MSG = 8  # witness values per row
LIGERO_QUERIES = 8  # opened columns; each row carries as many random values to hide them
LIGERO_ROW = LIGERO_MSG + LIGERO_QUERIES  # values that fix one row polynomial
LIGERO_QUAD = 2 * LIGERO_ROW - 1  # values that fix a product of two row polynomials


@dataclass
class LigeroProof:
    root: bytes
    combined_row: List[int]  # values of the combined row polynomial at 1..LIGERO_ROW
    quad_tail: List[int]  # combined gate polynomial at LIGERO_MSG+1..LIGERO_QUAD (0 before)
    columns: List[List[int]]
    paths: List[List[bytes]]

    def size_bytes(self) -> int:
        elements = len(self.combined_row) + len(self.quad_tail) + sum(len(c) for c in self.columns)
        return HASH_BYTES * (1 + sum(len(p) for p in self.paths)) + ELEM_BYTES * elements


def lagrange_weights(count: int, x: int) -> List[int]:
    """Weights w with f(x) = sum_i w_i * f(i + 1) for every polynomial f of degree < count."""
    weights = []
    for i in range(1, count + 1):
        num = den = 1
        for j in range(1, count + 1):
            if j != i:
                num = num * (x - j) % MOD
                den = den * (i - j) % MOD
        weights.append(num * pow(den, -1, MOD) % MOD)
    return weights


def _dot(u: Sequence[int], v: Sequence[int]) -> int:
    return sum(a * b for a, b in zip(u, v)) % MOD


def _column_point(col: int) -> int:
    """Code positions lie outside 1..LIGERO_QUAD, where the witness values sit."""
    return LIGERO_QUAD + 1 + col


def _merkle_levels(leaves: List[bytes]) -> List[List[bytes]]:
    levels = [leaves]
    while len(levels[-1]) > 1:
        below = levels[-1]
        levels.append([hash_parts("node", below[i], below[i + 1]) for i in range(0, len(below), 2)])
    return levels


def _output_rows(outputs: Sequence[int]) -> List[List[int]]:
    padded = list(outputs) + [0] * (-len(outputs) % LIGERO_MSG)
    return [padded[i : i + LIGERO_MSG] for i in range(0, len(padded), LIGERO_MSG)]


def _ligero_queries(state: bytes, combined: Sequence[int], tail: Sequence[int], num_cols: int) -> List[int]:
    digest = hash_parts("ligero-queries", state, list(combined), list(tail))
    return random.Random(int.from_bytes(digest, "big")).sample(range(num_cols), LIGERO_QUERIES)


def prove_ligero(gates: Sequence[MulGate], num_cols: int = 128, seed: int = 11) -> LigeroProof:
    """Commit to encoded rows of x and y, then open two random combinations and some columns."""
    if num_cols < 2 * LIGERO_QUAD or num_cols & (num_cols - 1):
        raise ValueError("The number of columns must be a power of two and at least twice the product degree")
    outputs = _output_rows(public_outputs(gates))
    rng_seed = hash_parts("ligero-random", seed)
    rows: List[List[int]] = []
    for name in ("x", "y"):
        for r, values in enumerate(_output_rows([getattr(g, name) for g in gates])):
            rows.append(values + expand(rng_seed, f"{name}{r}", LIGERO_QUERIES))
    row_mask = expand(rng_seed, "row-mask", LIGERO_ROW)
    quad_mask = [0] * LIGERO_MSG + expand(rng_seed, "quad-mask", LIGERO_QUAD - LIGERO_MSG)

    points = [_column_point(c) for c in range(num_cols)]
    row_weights = [lagrange_weights(LIGERO_ROW, x) for x in points]
    quad_weights = [lagrange_weights(LIGERO_QUAD, x) for x in points]
    columns = [
        [_dot(row, rw) for row in rows] + [_dot(row_mask, rw), _dot(quad_mask, qw)]
        for rw, qw in zip(row_weights, quad_weights)
    ]
    levels = _merkle_levels([hash_parts("column", col) for col in columns])
    state = hash_parts("ligero-commit", outputs, levels[-1][0], num_cols)
    mix = expand(state, "rows", len(rows))
    gate_mix = expand(state, "gates", len(outputs))

    combined = [(row_mask[i] + _dot(mix, [row[i] for row in rows])) % MOD for i in range(LIGERO_ROW)]
    half = len(outputs)
    tail = []
    for x in range(LIGERO_MSG + 1, LIGERO_QUAD + 1):
        rw, zw = lagrange_weights(LIGERO_ROW, x), lagrange_weights(LIGERO_MSG, x)
        value = quad_mask[x - 1]
        for r in range(half):
            value += gate_mix[r] * (_dot(rows[r], rw) * _dot(rows[half + r], rw) - _dot(outputs[r], zw))
        tail.append(value % MOD)

    queries = _ligero_queries(state, combined, tail, num_cols)
    paths = [[level[(q >> h) ^ 1] for h, level in enumerate(levels[:-1])] for q in queries]
    return LigeroProof(levels[-1][0], combined, tail, [columns[q] for q in queries], paths)


def verify_ligero(proof: LigeroProof, outputs: Sequence[int], num_cols: int = 128) -> bool:
    z_rows = _output_rows(outputs)
    half = len(z_rows)
    if len(proof.combined_row) != LIGERO_ROW or len(proof.quad_tail) != LIGERO_QUAD - LIGERO_MSG:
        return False
    if len(proof.columns) != LIGERO_QUERIES or len(proof.paths) != LIGERO_QUERIES:
        return False
    state = hash_parts("ligero-commit", z_rows, proof.root, num_cols)
    mix = expand(state, "rows", 2 * half)
    gate_mix = expand(state, "gates", half)
    # Zero at the witness positions: this is the claim that every gate holds
    quad = [0] * LIGERO_MSG + list(proof.quad_tail)
    queries = _ligero_queries(state, proof.combined_row, proof.quad_tail, num_cols)
    for q, col, path in zip(queries, proof.columns, proof.paths):
        if len(col) != 2 * half + 2 or 1 << len(path) != num_cols:
            return False
        node = hash_parts("column", col)
        for h, sibling in enumerate(path):
            node = hash_parts("node", sibling, node) if (q >> h) & 1 else hash_parts("node", node, sibling)
        if node != proof.root:
            return False
        x = _column_point(q)
        if _dot(proof.combined_row, lagrange_weights(LIGERO_ROW, x)) != (_dot(mix, col) + col[-2]) % MOD:
            return False
        zw = lagrange_weights(LIGERO_MSG, x)
        gates = sum(gate_mix[r] * (col[r] * col[half + r] - _dot(z_rows[r], zw)) for r in range(half))
        if _dot(quad, lagrange_weights(LIGERO_QUAD, x)) != (gates + col[-1]) % MOD:
            return False
    return True


# --- 3. VOLE-in-the-Head (QuickSilver-style Batch Multiplication Check) ---


@dataclass
class VOLEitHProof:
    siblings: List[bytes]
    hidden_commit: bytes
    corrections: List[int]  # witness minus random VOLE input: x and y of every gate
    a0: int
    a1: int
    final_hash: bytes  # selects Delta

    def size_bytes(self) -> int:
        fixed = len(self.siblings) * SEED_BYTES + SEED_BYTES + HASH_BYTES
        return fixed + ELEM_BYTES * (len(self.corrections) + 2)


def prove_voleith(gates: Sequence[MulGate], num_leaves: int = 16, seed: int = 123) -> VOLEitHProof:
    """One repetition of QuickSilver with VOLEs from an all-but-one seed tree.

    With leaf tapes r_1..r_N the prover holds u = sum r_i and M = -sum i * r_i. A verifier who
    knows every tape but r_Delta gets Q = sum (Delta - i) * r_i = M + Delta * u. Then
    Q_x * Q_y - Delta^2 * z = M_x*M_y + Delta * (M_x*y + M_y*x) + Delta^2 * (x*y - z),
    and the last term vanishes exactly when the gate holds.
    """
    _check_party_count(num_leaves)
    witness = [v % MOD for g in gates for v in (g.x, g.y)]
    count = len(witness) + 1  # one more VOLE hides the two check values
    root = hash_parts("vole-root", seed)[:SEED_BYTES]
    seeds = seed_tree_leaves(root, num_leaves)
    tapes = [expand(sd, "vole", count) for sd in seeds]
    u = [sum(t[k] for t in tapes) % MOD for k in range(count)]
    macs = [-sum((i + 1) * t[k] for i, t in enumerate(tapes)) % MOD for k in range(count)]
    corrections = [(w - uk) % MOD for w, uk in zip(witness, u)]
    commits = [_commit_seed(p, sd) for p, sd in enumerate(seeds)]

    first_hash = hash_parts("vole-1", public_outputs(gates), commits, corrections)
    chis = expand(first_hash, "chi", len(gates))
    a0, a1 = macs[-1], u[-1]
    for i, chi in enumerate(chis):
        mx, my = macs[2 * i], macs[2 * i + 1]
        a0 += chi * (mx * my % MOD)
        a1 += chi * ((mx * witness[2 * i + 1] + my * witness[2 * i]) % MOD)
    a0, a1 = a0 % MOD, a1 % MOD
    final_hash = hash_parts("vole-2", first_hash, a0, a1)
    hidden = int.from_bytes(final_hash, "big") % num_leaves
    return VOLEitHProof(
        seed_tree_open(root, num_leaves, hidden), commits[hidden], corrections, a0, a1, final_hash
    )


def verify_voleith(proof: VOLEitHProof, outputs: Sequence[int], num_leaves: int = 16) -> bool:
    """Rebuild Q = M + Delta * w from the opened tapes and check B == A0 + Delta * A1."""
    _check_party_count(num_leaves)
    if len(proof.corrections) != 2 * len(outputs) or len(proof.siblings) != num_leaves.bit_length() - 1:
        return False
    hidden = int.from_bytes(proof.final_hash, "big") % num_leaves
    delta = hidden + 1
    seeds = seed_tree_rebuild(proof.siblings, num_leaves, hidden)
    commits = [proof.hidden_commit if sd is None else _commit_seed(p, sd) for p, sd in enumerate(seeds)]
    first_hash = hash_parts("vole-1", list(outputs), commits, proof.corrections)
    if hash_parts("vole-2", first_hash, proof.a0, proof.a1) != proof.final_hash:
        return False
    count = len(proof.corrections) + 1
    tapes = [(delta - i - 1, expand(sd, "vole", count)) for i, sd in enumerate(seeds) if sd is not None]
    keys = [sum(factor * t[k] for factor, t in tapes) % MOD for k in range(count)]
    keys = [(q + delta * dk) % MOD for q, dk in zip(keys, [*proof.corrections, 0])]
    check = keys[-1]
    for i, (chi, z) in enumerate(zip(expand(first_hash, "chi", len(outputs)), outputs)):
        check += chi * ((keys[2 * i] * keys[2 * i + 1] - delta * delta * z) % MOD)
    return check % MOD == (proof.a0 + delta * proof.a1) % MOD


def run_benchmarks() -> Dict[str, object]:
    """Compare MPCitH, Ligero, and VOLEitH proof sizes and prover latency."""
    gate_counts = [16, 64, 128, 256]
    rows = []
    for n in gate_counts:
        gates = make_circuit(n, seed=42 + n)
        outputs = public_outputs(gates)

        t0 = time.perf_counter()
        p_mpc = prove_mpcit_h(gates, num_parties=16, seed=n)
        mpc_ms = (time.perf_counter() - t0) * 1000.0
        assert verify_mpcit_h(p_mpc, outputs, num_parties=16)

        t1 = time.perf_counter()
        p_lig = prove_ligero(gates, seed=n)
        lig_ms = (time.perf_counter() - t1) * 1000.0
        assert verify_ligero(p_lig, outputs)

        t2 = time.perf_counter()
        p_vole = prove_voleith(gates, seed=n)
        vole_ms = (time.perf_counter() - t2) * 1000.0
        assert verify_voleith(p_vole, outputs)

        rows.append(
            {
                "gates": n,
                "mpc_bytes": p_mpc.size_bytes(),
                "ligero_bytes": p_lig.size_bytes(),
                "vole_bytes": p_vole.size_bytes(),
                "mpc_ms": round(mpc_ms, 3),
                "ligero_ms": round(lig_ms, 3),
                "vole_ms": round(vole_ms, 3),
            }
        )

    # Soundness test: one bad gate among 32
    bad_gates = make_circuit(32, seed=99)
    bad_gates[5] = MulGate(bad_gates[5].x, bad_gates[5].y, (bad_gates[5].z + 1) % MOD)
    bad_out = public_outputs(bad_gates)
    bad_gate_rejected = not (
        verify_mpcit_h(prove_mpcit_h(bad_gates, num_parties=16, seed=99), bad_out, num_parties=16)
        or verify_ligero(prove_ligero(bad_gates, seed=99), bad_out)
        or verify_voleith(prove_voleith(bad_gates, seed=99), bad_out)
    )
    assert bad_gate_rejected

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Post-Quantum ZK Proof Size: MPCitH vs Ligero vs VOLEitH",
        subtitle="Sizes of the produced proofs; MPCitH and VOLEitH with one repetition of 16 leaves",
        categories=[f"{r['gates']} gates" for r in rows],
        series=[
            ("MPCitH (N=16)", [r["mpc_bytes"] for r in rows]),
            ("Ligero RS", [r["ligero_bytes"] for r in rows]),
            ("VOLEitH", [r["vole_bytes"] for r in rows]),
        ],
        y_label="Proof Size (Bytes)",
        out_path=charts_dir / "proof_size_comparison.svg",
    )
    bar_chart(
        title="VOLE-in-the-Head Prover Latency Scaling",
        subtitle="Linear-time QuickSilver batch check over F_p",
        labels=[f"{r['gates']} gates" for r in rows],
        values=[r["vole_ms"] for r in rows],
        y_label="Prover Time (ms)",
        out_path=charts_dir / "voleith_prover_latency.svg",
    )

    return {
        "rows": rows,
        "bad_gate_rejected": bad_gate_rejected,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
