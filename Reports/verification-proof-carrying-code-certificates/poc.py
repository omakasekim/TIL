#!/usr/bin/env python3
"""Proof-Carrying Code (PCC): Proof Certificates & Tiny Trusted Checker.

Implements:
1. A minimal straight-line register bytecode with safe array loads/stores
   (LOAD arr, idx -> requires 0 <= idx < len(arr)), constants, offsets and masks.
2. One verification condition per memory access: the interval [lo, hi] of the index
   register at that program point lies inside the array.
3. Untrusted Automated Prover: a forward interval analysis that emits explicit,
   checkable derivation trees (AXIOM_PARAM, AXIOM_CONST, RULE_ADD, RULE_MASK,
   RULE_BOUNDS_OK) justifying every memory access.
4. Tiny Trusted Proof Checker (TCB): mechanically validates each certificate
   rule in O(|code| + |cert|) time without trusting the compiler or prover. Each rule
   must cite the definition that reaches the point where its value is used.
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass(frozen=True)
class Interval:
    lo: int
    hi: int

    def contains(self, other: "Interval") -> bool:
        return self.lo <= other.lo and other.hi <= self.hi


@dataclass(frozen=True)
class Instr:
    op: str  # CONST, ADD_CONST, CLAMP_MASK, LOAD, STORE
    dst: str
    src: str
    imm: int


@dataclass(frozen=True)
class ProofNode:
    """Explicit machine-checkable derivation node in a PCC certificate."""

    rule: str  # AXIOM_CONST, AXIOM_PARAM, RULE_ADD, RULE_MASK, RULE_BOUNDS_OK
    var: str
    interval: Interval
    children: Tuple["ProofNode", ...] = ()
    note: str = ""


def prover_generate_certificate(
    program: Sequence[Instr],
    preconditions: Dict[str, Interval],
    array_len: int,
) -> Tuple[List[ProofNode], float]:
    """Untrusted prover: performs a forward interval analysis
    to synthesize explicit ProofNode certificates for every LOAD/STORE instruction.
    """
    t0 = time.perf_counter()
    env: Dict[str, ProofNode] = {
        var: ProofNode("AXIOM_PARAM", var, iv)
        for var, iv in preconditions.items()
    }
    obligations: List[ProofNode] = []

    def source_proof(pc: int, var: str) -> ProofNode:
        if var not in env:
            raise ValueError(f"No known interval for {var} at pc={pc}")
        return env[var]

    for pc, ins in enumerate(program):
        if ins.op == "CONST":
            env[ins.dst] = ProofNode("AXIOM_CONST", ins.dst, Interval(ins.imm, ins.imm), note=f"pc={pc}")
        elif ins.op == "ADD_CONST":
            parent = source_proof(pc, ins.src)
            iv = Interval(parent.interval.lo + ins.imm, parent.interval.hi + ins.imm)
            env[ins.dst] = ProofNode("RULE_ADD", ins.dst, iv, children=(parent,), note=f"pc={pc}:+{ins.imm}")
        elif ins.op == "CLAMP_MASK":
            # Bitwise AND with (2^k - 1) guarantees result in [0, mask]
            parent = source_proof(pc, ins.src)
            iv = Interval(0, ins.imm)
            env[ins.dst] = ProofNode("RULE_MASK", ins.dst, iv, children=(parent,), note=f"pc={pc}:&{ins.imm}")
        elif ins.op in ("LOAD", "STORE"):
            idx_proof = source_proof(pc, ins.src)
            if not (0 <= idx_proof.interval.lo and idx_proof.interval.hi < array_len):
                raise ValueError(
                    f"Cannot prove memory safety at pc={pc}: {ins.src} in {idx_proof.interval} vs [0, {array_len - 1}]"
                )
            obligations.append(
                ProofNode(
                    "RULE_BOUNDS_OK",
                    ins.src,
                    idx_proof.interval,
                    children=(idx_proof,),
                    note=f"pc={pc}:len={array_len}",
                )
            )
            if ins.op == "LOAD":
                env.pop(ins.dst, None)  # array contents are unknown, so dst has no interval
        else:
            raise ValueError(f"Unknown op {ins.op}")

    prover_ms = (time.perf_counter() - t0) * 1000.0
    return obligations, prover_ms


PARAM = -1  # definition site of a register that still holds its precondition value


def _reaching_definitions(program: Sequence[Instr]) -> List[int]:
    """For each pc, the pc that last wrote the instruction's source register (or PARAM)."""
    last_write: Dict[str, int] = {}
    reaching: List[int] = []
    for pc, ins in enumerate(program):
        reaching.append(last_write.get(ins.src, PARAM))
        if ins.op != "STORE":  # STORE writes the array and only reads its dst register
            last_write[ins.dst] = pc
    return reaching


def _check_node(
    node: ProofNode,
    def_pc: int,
    preconditions: Dict[str, Interval],
    program: Sequence[Instr],
    reaching: Sequence[int],
) -> bool:
    """Trusted rule checker: `node` must derive the interval of `node.var` as written at `def_pc`."""
    if def_pc == PARAM:
        return node.rule == "AXIOM_PARAM" and preconditions.get(node.var) == node.interval
    ins = program[def_pc]
    if ins.dst != node.var or node.note.split(":")[0] != f"pc={def_pc}":
        return False
    if node.rule == "AXIOM_CONST":
        return ins.op == "CONST" and node.interval == Interval(ins.imm, ins.imm)
    if node.rule not in ("RULE_ADD", "RULE_MASK") or len(node.children) != 1:
        return False
    ch = node.children[0]
    if ch.var != ins.src or not _check_node(ch, reaching[def_pc], preconditions, program, reaching):
        return False
    if node.rule == "RULE_ADD":
        expected = Interval(ch.interval.lo + ins.imm, ch.interval.hi + ins.imm)
        return ins.op == "ADD_CONST" and node.interval == expected
    # Mask must be non-negative 2^k - 1
    valid_mask = ins.imm >= 0 and ((ins.imm + 1) & ins.imm) == 0
    return ins.op == "CLAMP_MASK" and valid_mask and node.interval == Interval(0, ins.imm)


def trusted_check_certificate(
    program: Sequence[Instr],
    preconditions: Dict[str, Interval],
    array_len: int,
    certificates: Sequence[ProofNode],
) -> Tuple[bool, float]:
    """Verify that every LOAD/STORE in `program` has a valid bounds proof certificate."""
    t0 = time.perf_counter()
    mem_pcs = [pc for pc, ins in enumerate(program) if ins.op in ("LOAD", "STORE")]
    if len(certificates) != len(mem_pcs):
        return False, (time.perf_counter() - t0) * 1000.0
    reaching = _reaching_definitions(program)
    for pc, cert in zip(mem_pcs, certificates):
        idx = cert.children[0] if len(cert.children) == 1 else None
        if (
            idx is None
            or cert.rule != "RULE_BOUNDS_OK"
            or cert.note != f"pc={pc}:len={array_len}"
            or not cert.var == idx.var == program[pc].src
            or cert.interval != idx.interval
            or not 0 <= cert.interval.lo <= cert.interval.hi < array_len
            or not _check_node(idx, reaching[pc], preconditions, program, reaching)
        ):
            return False, (time.perf_counter() - t0) * 1000.0
    return True, (time.perf_counter() - t0) * 1000.0


def build_safe_kernel(num_blocks: int, array_len: int = 256) -> List[Instr]:
    """Generate a bytecode kernel with `num_blocks` masked/offset array accesses."""
    prog: List[Instr] = []
    for b in range(num_blocks):
        r_mask = f"m{b}"
        r_idx = f"i{b}"
        prog.append(Instr("CLAMP_MASK", r_mask, "x", 63))      # [0, 63]
        prog.append(Instr("ADD_CONST", r_idx, r_mask, (b % 3) * 32))  # [0, 127] < 256
        prog.append(Instr("LOAD", "acc", r_idx, 0))
        prog.append(Instr("STORE", "acc", r_idx, 0))
    return prog


def count_cert_nodes(certs: Sequence[ProofNode]) -> int:
    def _cnt(n: ProofNode) -> int:
        return 1 + sum(_cnt(c) for c in n.children)

    return sum(_cnt(c) for c in certs)


def run_benchmarks() -> Dict[str, object]:
    """Benchmark PCC certificate size, prover time vs TCB checker time, and tamper rejection."""
    pre = {"x": Interval(-10000, 10000)}
    rows = []
    for blocks in (4, 16, 32, 64):
        prog = build_safe_kernel(blocks, array_len=256)
        certs, prover_ms = prover_generate_certificate(prog, pre, array_len=256)
        ok, checker_ms = trusted_check_certificate(prog, pre, array_len=256, certificates=certs)
        assert ok
        nodes = count_cert_nodes(certs)
        # Estimated, not serialized: 24 bytes per derivation node
        cert_bytes = nodes * 24
        rows.append(
            {
                "blocks": blocks,
                "instrs": len(prog),
                "mem_ops": blocks * 2,
                "cert_nodes": nodes,
                "cert_bytes": cert_bytes,
                "prover_ms": round(prover_ms, 3),
                "checker_ms": round(checker_ms, 3),
            }
        )

    # Soundness check 1: forged certificate claiming tighter interval
    prog_s = build_safe_kernel(4, array_len=256)
    certs_s, _ = prover_generate_certificate(prog_s, pre, array_len=256)
    forged = list(certs_s)
    forged[0] = ProofNode("RULE_BOUNDS_OK", forged[0].var, Interval(0, 1), children=forged[0].children, note=forged[0].note)
    forged_ok, _ = trusted_check_certificate(prog_s, pre, array_len=256, certificates=forged)
    assert not forged_ok

    # Soundness check 2: tampered bytecode (mask widened beyond array_len)
    tampered_prog = list(prog_s)
    tampered_prog[0] = Instr("CLAMP_MASK", "m0", "x", 511)
    tampered_ok, _ = trusted_check_certificate(tampered_prog, pre, array_len=256, certificates=certs_s)
    assert not tampered_ok

    charts_dir = Path(__file__).parent / "charts"
    bar_chart(
        title="Proof-Carrying Code: Certificate Size Scaling",
        subtitle="Derivation nodes at an estimated 24 bytes each grow linearly with memory operations",
        labels=[f"{r['instrs']} ins" for r in rows],
        values=[r["cert_bytes"] for r in rows],
        y_label="Estimated Certificate Size (Bytes)",
        out_path=charts_dir / "pcc_certificate_size.svg",
    )
    grouped_bar_chart(
        title="PCC Untrusted Prover vs Tiny Trusted Checker Latency",
        subtitle="TCB validates every array bounds derivation in linear time",
        categories=[f"{r['instrs']} ins" for r in rows],
        series=[
            ("Prover Synthesis (ms)", [r["prover_ms"] for r in rows]),
            ("TCB Checker (ms)", [r["checker_ms"] for r in rows]),
        ],
        y_label="Time (ms)",
        out_path=charts_dir / "pcc_prover_vs_checker.svg",
    )

    return {
        "rows": rows,
        "forged_cert_rejected": not forged_ok,
        "tampered_code_rejected": not tampered_ok,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
