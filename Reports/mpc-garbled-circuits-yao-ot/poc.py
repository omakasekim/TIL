#!/usr/bin/env python3
"""Secure Multi-Party Computation: Yao's Garbled Circuits (Free-XOR) & 1-out-of-2 OT.

Implements:
1. 1-out-of-2 Diffie-Hellman Oblivious Transfer (Chou-Orlandi / Bellare-Micali style)
   over a prime-order subgroup (q = 1000000007, p = 44*q + 1, a toy size), allowing Bob
   to obtain exactly one of Alice's two wire labels without revealing his choice bit.
2. Yao's Garbled Circuits with Point-and-Permute and Free-XOR optimization:
   - Global 128-bit offset Delta with LSB = 1
   - XOR gates require 0 ciphertexts (W_out^0 = W_a^0 XOR W_b^0)
   - AND gates use 4-row SHA-256 garbled tables ordered by permute bits
3. End-to-end Yao's Millionaires' Problem (W-bit unsigned comparison A > B) for
   W in {4, 8, 16, 32}, comparing Classic 4-Row Garbling vs. Free-XOR ciphertext counts.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

# Verified prime-order subgroup for 1-out-of-2 DH Oblivious Transfer
OT_Q = 1000000007
OT_P = 44 * OT_Q + 1  # 44000000309 (prime)
OT_G = pow(2, 44, OT_P)  # generator of order OT_Q

LABEL_BYTES = 16  # 128-bit wire labels
GROUP_BYTES = (OT_P.bit_length() + 7) // 8


def _xor_bytes(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def _prf(ka: bytes, kb: bytes, gate_id: int) -> bytes:
    h = hashlib.sha256(ka + kb + gate_id.to_bytes(4, "big")).digest()
    return h[:LABEL_BYTES]


def _ot_kdf(group_elem: int, index: int) -> bytes:
    return hashlib.sha256(f"{group_elem}|{index}".encode()).digest()[:LABEL_BYTES]


# ---------------------------------------------------------------------------
# 1. 1-out-of-2 Diffie-Hellman Oblivious Transfer
# ---------------------------------------------------------------------------

def oblivious_transfer_1_of_2(m0: bytes, m1: bytes, choice_bit: int, rng: random.Random) -> bytes:
    """Execute 1-out-of-2 OT: Sender holds (m0, m1), Receiver holds choice_bit in {0, 1}."""
    assert len(m0) == LABEL_BYTES and len(m1) == LABEL_BYTES and choice_bit in (0, 1)
    # Sender setup
    a = rng.randrange(1, OT_Q)
    cap_a = pow(OT_G, a, OT_P)
    cap_a_inv = pow(cap_a, OT_P - 2, OT_P)

    # Receiver query
    r = rng.randrange(1, OT_Q)
    gr = pow(OT_G, r, OT_P)
    cap_b = gr if choice_bit == 0 else (cap_a * gr) % OT_P

    # Sender response (cap_b is uniform in the subgroup for either choice_bit)
    k0 = _ot_kdf(pow(cap_b, a, OT_P), 0)
    k1 = _ot_kdf(pow((cap_b * cap_a_inv) % OT_P, a, OT_P), 1)
    e0 = _xor_bytes(m0, k0)
    e1 = _xor_bytes(m1, k1)

    # Receiver decryption
    kb = _ot_kdf(pow(cap_a, r, OT_P), choice_bit)
    return _xor_bytes(e0 if choice_bit == 0 else e1, kb)


# ---------------------------------------------------------------------------
# 2. Boolean Circuit & Yao Garbled Circuits (Free-XOR + Point-and-Permute)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Gate:
    gate_id: int
    op: str  # "XOR" or "AND"
    in_a: int
    in_b: int
    out: int


@dataclass
class BooleanCircuit:
    n_wires: int
    alice_wires: List[int]
    bob_wires: List[int]
    const_one_wire: int
    output_wire: int
    gates: List[Gate]


def build_greater_than_circuit(bit_width: int) -> BooleanCircuit:
    """Build W-bit unsigned comparator circuit computing (A > B) using XOR and AND gates.

    Recurrence from LSB (i=0) to MSB (i=W-1):
      gt_0 = 0
      gt_{i+1} = (a_i & ~b_i) | (~(a_i ^ b_i) & gt_i)
               = gt_i ^ ((a_i ^ gt_i) & ((b_i ^ 1) ^ gt_i))  -- exact 1 AND + 4 XOR per bit!
    Verify truth table for (a, b, gt) -> next_gt:
      a=1, b=0 -> (1^gt) & (1^gt) = 1^gt -> gt ^ (1^gt) = 1
      a=0, b=1 -> gt & gt = gt -> gt ^ gt = 0
      a=b      -> (a^gt) & (a^1^gt) = 0 -> gt ^ 0 = gt
    """
    alice_wires = list(range(bit_width))
    bob_wires = list(range(bit_width, 2 * bit_width))
    const_one = 2 * bit_width
    next_wire = const_one + 1
    gates: List[Gate] = []
    gid = 0

    def add_gate(op: str, a: int, b: int) -> int:
        nonlocal next_wire, gid
        out = next_wire
        next_wire += 1
        gates.append(Gate(gid, op, a, b, out))
        gid += 1
        return out

    # Bit 0: gt_1 = a_0 & (b_0 ^ 1)
    nb0 = add_gate("XOR", bob_wires[0], const_one)
    gt = add_gate("AND", alice_wires[0], nb0)

    for i in range(1, bit_width):
        a_i = alice_wires[i]
        b_i = bob_wires[i]
        nb_i = add_gate("XOR", b_i, const_one)
        t1 = add_gate("XOR", a_i, gt)
        t2 = add_gate("XOR", nb_i, gt)
        t3 = add_gate("AND", t1, t2)
        gt = add_gate("XOR", gt, t3)

    return BooleanCircuit(
        n_wires=next_wire,
        alice_wires=alice_wires,
        bob_wires=bob_wires,
        const_one_wire=const_one,
        output_wire=gt,
        gates=gates,
    )


def garble_circuit(circuit: BooleanCircuit, rng: random.Random) -> Tuple[Dict[int, Tuple[bytes, bytes]], Dict[int, List[bytes]], int]:
    """Garble circuit using Free-XOR + Point-and-Permute.

    Returns (wire labels, garbled tables, decode bit). The decode bit is the permute bit of
    the output wire's 0-label. Sending both output labels instead would give the evaluator
    Delta (their XOR), and with it every other label in the circuit.
    """
    delta_raw = bytearray(rng.getrandbits(8) for _ in range(LABEL_BYTES))
    delta_raw[-1] |= 1  # Ensure LSB(Delta) == 1 so label0 and label1 have opposite permute bits
    delta = bytes(delta_raw)

    wire_labels: Dict[int, Tuple[bytes, bytes]] = {}
    for w in circuit.alice_wires + circuit.bob_wires + [circuit.const_one_wire]:
        l0 = bytes(rng.getrandbits(8) for _ in range(LABEL_BYTES))
        wire_labels[w] = (l0, _xor_bytes(l0, delta))

    garbled_tables: Dict[int, List[bytes]] = {}
    for g in circuit.gates:
        a0, a1 = wire_labels[g.in_a]
        b0, b1 = wire_labels[g.in_b]
        if g.op == "XOR":
            out0 = _xor_bytes(a0, b0)
            wire_labels[g.out] = (out0, _xor_bytes(out0, delta))
        else:
            out0 = bytes(rng.getrandbits(8) for _ in range(LABEL_BYTES))
            out1 = _xor_bytes(out0, delta)
            wire_labels[g.out] = (out0, out1)
            table = [b""] * 4
            for va, la in ((0, a0), (1, a1)):
                for vb, lb in ((0, b0), (1, b1)):
                    pa = la[-1] & 1
                    pb = lb[-1] & 1
                    idx = (pa << 1) | pb
                    target = out1 if (va & vb) else out0
                    table[idx] = _xor_bytes(_prf(la, lb, g.gate_id), target)
            garbled_tables[g.gate_id] = table

    out0 = wire_labels[circuit.output_wire][0]
    return wire_labels, garbled_tables, out0[-1] & 1


def evaluate_garbled_circuit(
    circuit: BooleanCircuit,
    active_labels: Dict[int, bytes],
    garbled_tables: Dict[int, List[bytes]],
    decode_bit: int,
) -> int:
    wires = dict(active_labels)
    for g in circuit.gates:
        la = wires[g.in_a]
        lb = wires[g.in_b]
        if g.op == "XOR":
            wires[g.out] = _xor_bytes(la, lb)
        else:
            idx = ((la[-1] & 1) << 1) | (lb[-1] & 1)
            wires[g.out] = _xor_bytes(_prf(la, lb, g.gate_id), garbled_tables[g.gate_id][idx])
    return (wires[circuit.output_wire][-1] & 1) ^ decode_bit


def communication_bytes(bit_width: int, table_ciphertexts: int) -> int:
    """Bytes the two parties exchange for one W-bit comparison.

    Alice sends W input labels, the constant-one label, the garbled tables and one decode
    byte. Each of Bob's W bits takes one OT: two group elements and two ciphertexts.
    """
    labels = bit_width + 1 + 2 * bit_width + table_ciphertexts
    return labels * LABEL_BYTES + 2 * bit_width * GROUP_BYTES + 1


def run_millionaires_protocol(alice_val: int, bob_val: int, bit_width: int, rng: random.Random) -> Tuple[int, int, int]:
    """Full 2PC Yao Millionaires' Protocol (Alice garbles, Bob receives labels via OT)."""
    circuit = build_greater_than_circuit(bit_width)
    wire_labels, garbled_tables, decode_bit = garble_circuit(circuit, rng)

    active: Dict[int, bytes] = {}
    # Alice sends her own input labels directly + constant 1 label
    for i, w in enumerate(circuit.alice_wires):
        bit = (alice_val >> i) & 1
        active[w] = wire_labels[w][bit]
    active[circuit.const_one_wire] = wire_labels[circuit.const_one_wire][1]

    # Bob obtains his input labels via 1-out-of-2 Oblivious Transfer
    for i, w in enumerate(circuit.bob_wires):
        bit = (bob_val >> i) & 1
        l0, l1 = wire_labels[w]
        active[w] = oblivious_transfer_1_of_2(l0, l1, bit, rng)

    result = evaluate_garbled_circuit(circuit, active, garbled_tables, decode_bit)
    classic_ciphertexts = 4 * len(circuit.gates)
    freexor_ciphertexts = 4 * len(garbled_tables)
    return result, classic_ciphertexts, freexor_ciphertexts


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2026)

    widths = [4, 8, 16, 32]
    classic_cts: List[float] = []
    freexor_cts: List[float] = []
    total_bytes_freexor: List[float] = []
    total_bytes_classic: List[float] = []
    bench: Dict[str, Dict[str, object]] = {}

    for w in widths:
        mask = (1 << w) - 1
        a = rng.randint(0, mask)
        b = rng.randint(0, mask)
        res, c_ct, f_ct = run_millionaires_protocol(a, b, w, rng)
        assert res == (1 if a > b else 0)
        classic_cts.append(float(c_ct))
        freexor_cts.append(float(f_ct))
        b_free = communication_bytes(w, f_ct)
        b_clas = communication_bytes(w, c_ct)
        total_bytes_freexor.append(float(b_free))
        total_bytes_classic.append(float(b_clas))
        bench[f"{w}-bit"] = {
            "total_gates": c_ct // 4,
            "and_gates": f_ct // 4,
            "xor_gates": (c_ct - f_ct) // 4,
            "classic_ciphertexts": c_ct,
            "freexor_ciphertexts": f_ct,
            "ciphertext_reduction_pct": round(100.0 * (1.0 - f_ct / c_ct), 1),
            "freexor_comm_bytes": b_free,
        }

    grouped_bar_chart(
        title="Yao's Garbled Circuits: Classic 4-Row vs. Free-XOR Ciphertexts",
        subtitle="W-bit Millionaires' Comparator (A > B): Free-XOR eliminates 100% of XOR gate tables",
        categories=[f"{w}-bit" for w in widths],
        series=[("Classic 4-Row Garbling", classic_cts), ("Free-XOR Garbling", freexor_cts)],
        y_label="128-bit Ciphertexts in Garbled Tables",
        out_path=out_dir / "garbled_circuit_ciphertexts.svg",
    )

    line_chart(
        title="End-to-End 2PC Communication Bandwidth (Garbled Tables + OT Labels)",
        subtitle="Total bytes transferred between Garbler and Evaluator across integer bit-widths",
        x_labels=[f"{w}-bit" for w in widths],
        series=[("Classic Yao + OT (bytes)", total_bytes_classic), ("Free-XOR Yao + OT (bytes)", total_bytes_freexor)],
        y_label="Total Bytes Transferred",
        out_path=out_dir / "yao_ot_protocol_cost.svg",
    )

    return {"benchmarks": bench}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
