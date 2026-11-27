#!/usr/bin/env python3
"""PhD Year 2: Linux Kernel eBPF Verifier Abstract Domain (`tnum` + Interval Product).

Implements the exact Linux kernel eBPF tristate number (`tnum`) abstract domain
and its reduced product with unsigned 64-bit intervals [umin, umax]:
- Tnum(value, mask): concretizes to {x : (x & ~mask) == value}, invariant (value & mask) == 0
- Exact transfer functions from kernel/bpf/tnum.c:
  tnum_add (ripple-carry propagation!), tnum_sub, tnum_and, tnum_or, tnum_xor,
  tnum_lshift, tnum_rshift, tnum_mul, tnum_intersect
- Reduced product (`RegState`): tightens [umin, umax] <-> tnum after every op/branch
- Mini eBPF bytecode verifier checking packet-buffer pointer arithmetic safety
  (rejecting potential out-of-bounds reads/writes, accepting proven-safe programs)
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


def _mask_bits(bits: int) -> int:
    return (1 << bits) - 1


@dataclass(frozen=True)
class Tnum:
    """Tristate number over `bits`-wide unsigned integers (default 64-bit)."""

    value: int
    mask: int
    bits: int = 64

    def __post_init__(self) -> None:
        m = _mask_bits(self.bits)
        if (self.value & ~m) != 0 or (self.mask & ~m) != 0:
            raise ValueError("Tnum value/mask out of bit-width range")
        if (self.value & self.mask) != 0:
            raise ValueError(f"Tnum invariant violated: value={self.value:#x} & mask={self.mask:#x} != 0")

    @classmethod
    def const(cls, v: int, bits: int = 64) -> Tnum:
        return cls(v & _mask_bits(bits), 0, bits)

    @classmethod
    def unknown(cls, bits: int = 64) -> Tnum:
        return cls(0, _mask_bits(bits), bits)

    def umin(self) -> int:
        return self.value

    def umax(self) -> int:
        return self.value | self.mask

    def unknown_bit_count(self) -> int:
        return self.mask.bit_count()

    def contains(self, x: int) -> bool:
        m = _mask_bits(self.bits)
        x &= m
        return (x & (~self.mask & m)) == self.value


def tnum_lshift(a: Tnum, shift: int) -> Tnum:
    m = _mask_bits(a.bits)
    return Tnum((a.value << shift) & m, (a.mask << shift) & m, a.bits)


def tnum_rshift(a: Tnum, shift: int) -> Tnum:
    return Tnum(a.value >> shift, a.mask >> shift, a.bits)


def tnum_add(a: Tnum, b: Tnum) -> Tnum:
    """Exact Linux kernel tnum_add with carry uncertainty propagation."""
    assert a.bits == b.bits
    m = _mask_bits(a.bits)
    sm = (a.mask + b.mask) & m
    sv = (a.value + b.value) & m
    sigma = (sm + sv) & m
    chi = sigma ^ sv
    mu = (chi | a.mask | b.mask) & m
    return Tnum(sv & (~mu & m), mu, a.bits)


def tnum_sub(a: Tnum, b: Tnum) -> Tnum:
    """Exact Linux kernel tnum_sub with borrow uncertainty propagation."""
    assert a.bits == b.bits
    m = _mask_bits(a.bits)
    dv = (a.value - b.value) & m
    alpha = (dv + a.mask) & m
    beta = (dv - b.mask) & m
    chi = alpha ^ beta
    mu = (chi | a.mask | b.mask) & m
    return Tnum(dv & (~mu & m), mu, a.bits)


def tnum_and(a: Tnum, b: Tnum) -> Tnum:
    assert a.bits == b.bits
    alpha = a.value | a.mask
    beta = b.value | b.mask
    v = a.value & b.value
    return Tnum(v, (alpha & beta) & ~v, a.bits)


def tnum_or(a: Tnum, b: Tnum) -> Tnum:
    assert a.bits == b.bits
    v = a.value | b.value
    mu = a.mask | b.mask
    return Tnum(v, mu & ~v, a.bits)


def tnum_xor(a: Tnum, b: Tnum) -> Tnum:
    assert a.bits == b.bits
    v = a.value ^ b.value
    mu = a.mask | b.mask
    return Tnum(v & ~mu, mu, a.bits)


def tnum_mul(a: Tnum, b: Tnum) -> Tnum:
    """Exact Linux kernel tnum_mul via shift-and-add accumulation."""
    assert a.bits == b.bits
    m = _mask_bits(a.bits)
    acc_v = (a.value * b.value) & m
    acc_m = Tnum.const(0, a.bits)
    av, am = a.value, a.mask
    bv, bm = b.value, b.mask
    for _ in range(a.bits):
        if av & 1:
            acc_m = tnum_add(acc_m, Tnum(0, bm, a.bits))
        elif am & 1:
            acc_m = tnum_add(acc_m, Tnum(0, (bv | bm) & m, a.bits))
        av >>= 1
        am >>= 1
        bv = (bv << 1) & m
        bm = (bm << 1) & m
    return tnum_add(Tnum.const(acc_v, a.bits), acc_m)


def tnum_range(lo: int, hi: int, bits: int = 64) -> Tnum:
    """Tightest Tnum enclosing the unsigned interval [lo, hi]."""
    m = _mask_bits(bits)
    lo &= m
    hi &= m
    chi = lo ^ hi
    if chi == 0:
        return Tnum.const(lo, bits)
    # Highest differing bit and all lower bits become unknown
    highest_bit = chi.bit_length()
    delta = (1 << highest_bit) - 1
    return Tnum(lo & (~delta & m), delta & m, bits)


def tnum_intersect(a: Tnum, b: Tnum) -> Tnum:
    """Meet operator of two compatible Tnums."""
    assert a.bits == b.bits
    v = a.value | b.value
    mu = a.mask & b.mask
    return Tnum(v & ~mu, mu, a.bits)


# ---------------------------------------------------------------------------
# Reduced Product Domain: Tnum x Unsigned Interval [umin, umax]
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RegState:
    tnum: Tnum
    umin: int
    umax: int

    def sync(self) -> RegState:
        """Reduced product refinement (mirrors Linux __update_reg_bounds + __reg_deduce_bounds)."""
        # 1. Tighten interval from tnum
        lo = max(self.umin, self.tnum.umin())
        hi = min(self.umax, self.tnum.umax())
        if lo > hi:
            lo = hi
        # 2. Tighten tnum from interval
        range_tn = tnum_range(lo, hi, self.tnum.bits)
        refined_tn = tnum_intersect(self.tnum, range_tn)
        lo = max(lo, refined_tn.umin())
        hi = min(hi, refined_tn.umax())
        return RegState(refined_tn, lo, hi)


def verify_ebpf_packet_program(
    ops: Sequence[Tuple[str, int]],
    packet_len: int,
    use_tnum: bool = True,
) -> Tuple[bool, RegState]:
    """Symbolically execute an eBPF scalar offset computation starting from unknown R1,
    then check if packet[R1] is provably within [0, packet_len - 1].

    Ops: ('AND', imm), ('OR', imm), ('ADD', imm), ('LSH', imm), ('RSH', imm), ('JLT_GUARD', imm)
    """
    st = RegState(Tnum.unknown(64), 0, _mask_bits(64))
    for op, imm in ops:
        if op == "AND":
            if use_tnum:
                tn = tnum_and(st.tnum, Tnum.const(imm))
                st = RegState(tn, 0, min(st.umax, imm)).sync()
            else:
                st = RegState(Tnum.unknown(64), 0, min(st.umax, imm))
        elif op == "OR":
            if use_tnum:
                tn = tnum_or(st.tnum, Tnum.const(imm))
                st = RegState(tn, max(st.umin, imm), st.umax | imm).sync()
            else:
                st = RegState(Tnum.unknown(64), max(st.umin, imm), _mask_bits(64))
        elif op == "ADD":
            if use_tnum:
                tn = tnum_add(st.tnum, Tnum.const(imm))
                st = RegState(tn, (st.umin + imm) & _mask_bits(64), min(_mask_bits(64), st.umax + imm)).sync()
            else:
                st = RegState(Tnum.unknown(64), (st.umin + imm) & _mask_bits(64), min(_mask_bits(64), st.umax + imm))
        elif op == "LSH":
            if use_tnum:
                tn = tnum_lshift(st.tnum, imm)
                st = RegState(tn, (st.umin << imm) & _mask_bits(64), min(_mask_bits(64), st.umax << imm)).sync()
            else:
                st = RegState(Tnum.unknown(64), (st.umin << imm) & _mask_bits(64), min(_mask_bits(64), st.umax << imm))
        elif op == "RSH":
            if use_tnum:
                tn = tnum_rshift(st.tnum, imm)
                st = RegState(tn, st.umin >> imm, st.umax >> imm).sync()
            else:
                st = RegState(Tnum.unknown(64), st.umin >> imm, st.umax >> imm)
        elif op == "JLT_GUARD":
            hi = min(st.umax, imm - 1)
            st = RegState(st.tnum, st.umin, hi).sync() if use_tnum else RegState(Tnum.unknown(64), st.umin, hi)
        else:
            raise ValueError(f"Unknown op: {op}")

    safe = st.umax < packet_len
    return safe, st


def run_benchmarks() -> Dict[str, object]:
    # Compare Interval-only vs Reduced-Product (Tnum + Interval) across realistic eBPF bit-twiddling idioms
    programs: List[Tuple[str, List[Tuple[str, int]], int]] = [
        ("Align4+Off", [("AND", 0x3C), ("ADD", 4)], 68),
        ("Mask+Or+Shift", [("AND", 0x0F), ("OR", 0x10), ("LSH", 2)], 128),
        ("HdrLen*4", [("AND", 0x0F), ("LSH", 2), ("ADD", 14)], 78),
        ("Branch+Mask", [("JLT_GUARD", 256), ("AND", 0x18), ("ADD", 8)], 36),
        ("ShiftDown+Add", [("AND", 0xFF), ("RSH", 3), ("ADD", 2)], 35),
    ]

    rows: List[Dict[str, object]] = []
    for name, ops, pkt_len in programs:
        safe_int, st_int = verify_ebpf_packet_program(ops, pkt_len, use_tnum=False)
        safe_tn, st_tn = verify_ebpf_packet_program(ops, pkt_len, use_tnum=True)
        rows.append(
            {
                "program": name,
                "packet_len": pkt_len,
                "interval_umax": min(st_int.umax, 1024),  # cap display for unbounded OR case
                "interval_exact_umax": st_int.umax,
                "tnum_umax": st_tn.umax,
                "tnum_unknown_bits": st_tn.tnum.unknown_bit_count(),
                "interval_verified": safe_int,
                "tnum_verified": safe_tn,
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="eBPF Verifier Precision: Interval-Only vs Tnum+Interval Reduced Product",
        subtitle="Proved upper bound umax on packet offset (lower is tighter; unbounded capped at 1024)",
        categories=[str(r["program"]) for r in rows],
        series=[
            ("Interval-Only umax", [float(r["interval_umax"]) for r in rows]),
            ("Tnum+Interval umax", [float(r["tnum_umax"]) for r in rows]),
        ],
        y_label="Proved umax Bound",
        out_path=charts_dir / "ebpf_tnum_precision.svg",
    )

    bar_chart(
        title="Remaining Unknown Bits in Tnum State After Bitwise Idioms",
        subtitle="64-bit register starts with 64 unknown bits; bitwise ops collapse uncertainty",
        labels=[str(r["program"]) for r in rows],
        values=[float(r["tnum_unknown_bits"]) for r in rows],
        y_label="Unknown Bits (popcount(mask))",
        out_path=charts_dir / "ebpf_verifier_states.svg",
    )

    return {"programs": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
