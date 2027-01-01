#!/usr/bin/env python3
"""Master's Year 2: Compilers — WebAssembly Linear Memory Sandboxing & SFI.

Implements a stack-based WebAssembly-style bytecode interpreter with a 64 KiB
linear memory and compares three Software Fault Isolation (SFI) strategies:
1. Explicit Bounds-Check SFI: inserts 2 extra instructions (CMP + JAE trap) on
   every load/store to guarantee addr + width <= mem_size.
2. Bitmasking SFI: inserts 1 branchless AND instruction (addr & (2^k - 1)) to
   confine all accesses within a power-of-two sandbox region.
3. Guard-Page Virtual Memory SFI (Wasmtime/V8 4 GiB + 2 GiB guard model):
   0 explicit bounds-check instructions on 32-bit base + constant offset;
   hardware MMU traps on out-of-bounds access into unmapped guard pages.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


class SandboxTrap(Exception):
    """Raised when an out-of-bounds memory access is trapped by SFI or guard pages."""


@dataclass
class VMStats:
    base_instructions: int = 0
    sfi_extra_instructions: int = 0
    memory_ops: int = 0
    traps_caught: int = 0

    @property
    def instruction_overhead_pct(self) -> float:
        return (self.sfi_extra_instructions / max(self.base_instructions, 1)) * 100.0


class WasmSFIVM:
    """Stack VM with 64 KiB linear memory supporting 3 SFI enforcement modes."""

    def __init__(self, mem_size: int = 65536, mode: str = "bounds_check") -> None:
        assert mem_size > 0 and (mem_size & (mem_size - 1)) == 0, "mem_size must be power of two"
        assert mode in {"bounds_check", "bitmask", "guard_page"}
        self.mem_size = mem_size
        self.mask = mem_size - 1
        self.mode = mode
        # Bitmask mode can start an access at the last byte, so 3 spare bytes follow the heap
        self.memory = bytearray(mem_size + (3 if mode == "bitmask" else 0))
        self.stack: List[int] = []
        self.stats = VMStats()

    def resolve_addr(self, base: int, offset: int, width: int = 4) -> int:
        self.stats.memory_ops += 1
        eff = (base & 0xFFFFFFFF) + offset
        if self.mode == "bounds_check":
            # 2 extra instructions: cmp + branch-to-trap
            self.stats.sfi_extra_instructions += 2
            if eff < 0 or eff + width > self.mem_size:
                self.stats.traps_caught += 1
                raise SandboxTrap(f"Bounds-check trap at eff={eff}")
            return eff
        if self.mode == "bitmask":
            # 1 extra branchless AND instruction; wraps safely inside sandbox
            self.stats.sfi_extra_instructions += 1
            return eff & self.mask
        # guard_page: 0 explicit instructions; hardware MMU traps on guard region
        if eff < 0 or eff + width > self.mem_size:
            self.stats.traps_caught += 1
            raise SandboxTrap(f"Hardware SIGSEGV guard-page trap at eff={eff}")
        return eff

    def execute(self, program: List[Tuple[str, int]]) -> int:
        for op, arg in program:
            self.stats.base_instructions += 1
            if op == "CONST":
                self.stack.append(arg)
            elif op == "ADD":
                b, a = self.stack.pop(), self.stack.pop()
                self.stack.append((a + b) & 0xFFFFFFFF)
            elif op == "STORE32":
                val = self.stack.pop()
                base = self.stack.pop()
                addr = self.resolve_addr(base, arg, width=4)
                self.memory[addr : addr + 4] = val.to_bytes(4, "little")
            elif op == "LOAD32":
                base = self.stack.pop()
                addr = self.resolve_addr(base, arg, width=4)
                val = int.from_bytes(self.memory[addr : addr + 4], "little")
                self.stack.append(val)
            else:
                raise ValueError(f"Unknown opcode: {op}")
        return self.stack[-1] if self.stack else 0


def build_workload(num_ops: int, mem_ratio: float, seed: int = 42) -> List[Tuple[str, int]]:
    """Generate a valid deterministic Wasm instruction stream with given memory-op ratio."""
    rng = random.Random(seed)
    prog: List[Tuple[str, int]] = [("CONST", 0)]
    for i in range(num_ops):
        if rng.random() < mem_ratio:
            addr = (rng.randrange(0, 1024)) * 4
            if i % 2 == 0:
                prog.extend([("CONST", addr), ("CONST", i & 0xFFFF), ("STORE32", 0)])
            else:
                prog.extend([("CONST", addr), ("LOAD32", 0), ("ADD", 0)])
        else:
            prog.extend([("CONST", i & 0xFF), ("ADD", 0)])
    return prog


def test_attack_containment() -> Dict[str, int]:
    """Verify containment of 100 adversarial out-of-bounds memory probes."""
    rng = random.Random(77)
    probes = [65536 + rng.randrange(0, 1_000_000) for _ in range(100)]
    results: Dict[str, int] = {}
    for mode in ("bounds_check", "bitmask", "guard_page"):
        vm = WasmSFIVM(mem_size=65536, mode=mode)
        contained = 0
        for bad_addr in probes:
            try:
                addr = vm.resolve_addr(bad_addr, 0, width=4)
                # No trap: contained only if all 4 bytes lie in the sandbox's own memory
                contained += 0 <= addr and addr + 4 <= len(vm.memory)
            except SandboxTrap:
                contained += 1
        results[mode] = contained
    return results


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    mem_ratios = [0.10, 0.25, 0.40, 0.60, 0.80]
    bc_ov: List[float] = []
    bm_ov: List[float] = []
    gp_ov: List[float] = []
    table: Dict[str, Dict[str, float]] = {}

    for ratio in mem_ratios:
        prog = build_workload(num_ops=1200, mem_ratio=ratio, seed=42 + int(ratio * 100))
        vms = {m: WasmSFIVM(mem_size=65536, mode=m) for m in ("bounds_check", "bitmask", "guard_page")}
        for vm in vms.values():
            vm.execute(prog)
        bc = round(vms["bounds_check"].stats.instruction_overhead_pct, 2)
        bm = round(vms["bitmask"].stats.instruction_overhead_pct, 2)
        gp = round(vms["guard_page"].stats.instruction_overhead_pct, 2)
        bc_ov.append(bc)
        bm_ov.append(bm)
        gp_ov.append(gp)
        table[f"{int(ratio * 100)}pct_mem"] = {
            "bounds_check_overhead_pct": bc,
            "bitmask_overhead_pct": bm,
            "guard_page_overhead_pct": gp,
        }

    containment = test_attack_containment()

    line_chart(
        title="SFI Dynamic Instruction Overhead vs. Workload Memory Intensity",
        subtitle="Extra sandbox instructions executed relative to base Wasm bytecode across 3 SFI designs",
        x_labels=[f"{int(r * 100)}%" for r in mem_ratios],
        series=[
            ("Bounds-Check SFI (+2 insns/mem)", bc_ov),
            ("Bitmasking SFI (+1 insn/mem)", bm_ov),
            ("Guard-Page MMU SFI (+0 insns/mem)", gp_ov),
        ],
        y_label="Instruction Overhead (%)",
        out_path=out_dir / "sfi_instruction_overhead.svg",
    )

    bar_chart(
        title="Adversarial Out-of-Bounds Memory Probe Containment (100 Attacks)",
        subtitle="All 3 SFI mechanisms achieve 100% host-memory isolation (trap or masked wrap-around)",
        labels=["Bounds-Check", "Bitmasking SFI", "Guard-Page MMU"],
        values=[float(containment["bounds_check"]), float(containment["bitmask"]), float(containment["guard_page"])],
        y_label="Contained Attacks / 100",
        out_path=out_dir / "wasm_sandbox_containment.svg",
        colors=["#38bdf8", "#f59e0b", "#34d399"],
    )

    return {"overhead_by_mem_ratio": table, "attack_containment_pct": containment}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
