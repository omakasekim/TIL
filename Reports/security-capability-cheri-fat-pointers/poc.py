#!/usr/bin/env python3
"""Master's Year 2: Security — CHERI Capability Hardware & Fat Pointers.

Implements:
1. CHERI 128-bit Architectural Capability (`Capability(addr, base, length, perms, tag)`):
   - Hardware-maintained 1-bit `tag` (never set on a pointer forged from an integer).
   - Strict Monotonicity (`derive` can only narrow `[base, base+length)` and
     intersect `perms`, never widen bounds or escalate privileges).
   - Fine-grained hardware spatial bounds & permission checking on every load/store.
2. Evaluates 5 classic C/C++ memory-corruption exploit classes (Heap Buffer
   Overflow, Sub-Object Struct Overflow, Forged Pointer Dereference, Write to
   Read-Only Data, Privilege Escalation via Bounds Widening) under Unsafe Raw
   Pointers vs. CHERI Capabilities.
3. Models DRAM footprint overhead of 128-bit capabilities vs. 64-bit pointers
   across pointer-density workloads (10% to 80% pointers in heap objects).
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

PERM_READ = 1 << 0
PERM_WRITE = 1 << 1
PERM_EXEC = 1 << 2


class CHERITrap(PermissionError):
    """Hardware capability exception (Tag, Bounds, or Permission Violation)."""


@dataclass(frozen=True)
class Capability:
    addr: int
    base: int
    length: int
    perms: int
    tag: bool = True

    def derive(self, new_base: int, new_length: int, new_perms: int) -> "Capability":
        """Monotonic capability derivation: bounds may only shrink, perms only drop."""
        if not self.tag:
            raise CHERITrap("Cannot derive from untagged capability")
        if new_base < self.base or (new_base + new_length) > (self.base + self.length) or new_length < 0:
            raise CHERITrap("Monotonicity violation: attempted to widen capability bounds")
        if (new_perms & ~self.perms) != 0:
            raise CHERITrap("Monotonicity violation: attempted to escalate capability permissions")
        return Capability(addr=new_base, base=new_base, length=new_length, perms=new_perms, tag=True)

    def offset(self, delta: int) -> "Capability":
        return Capability(addr=self.addr + delta, base=self.base, length=self.length, perms=self.perms, tag=self.tag)

    @staticmethod
    def forge_from_int(addr: int, base: int, length: int, perms: int) -> "Capability":
        """Casting a raw integer produces an untagged (tag=False) capability."""
        return Capability(addr=addr, base=base, length=length, perms=perms, tag=False)


class CHERIMemory:
    """Tagged memory enforcing CHERI capability checks on every load/store."""

    def __init__(self, size: int = 4096) -> None:
        self.mem = bytearray(size)
        self.root_cap = Capability(addr=0, base=0, length=size, perms=PERM_READ | PERM_WRITE | PERM_EXEC, tag=True)

    def _check(self, cap: Capability, width: int, req_perm: int) -> int:
        if width < 0:
            raise CHERITrap("Bounds violation: negative access width")
        if not cap.tag:
            raise CHERITrap("Tag violation: untagged/forged capability")
        if (cap.perms & req_perm) != req_perm:
            raise CHERITrap("Permission violation")
        if cap.addr < cap.base or (cap.addr + width) > (cap.base + cap.length):
            raise CHERITrap(f"Bounds violation: addr={cap.addr} outside [{cap.base}, {cap.base + cap.length})")
        return cap.addr

    def store(self, cap: Capability, data: bytes) -> None:
        pos = self._check(cap, len(data), PERM_WRITE)
        self.mem[pos : pos + len(data)] = data

    def load(self, cap: Capability, length: int) -> bytes:
        pos = self._check(cap, length, PERM_READ)
        return bytes(self.mem[pos : pos + length])


class RawMemory:
    """Flat memory behind plain integer pointers: no tags, bounds or permissions."""

    def __init__(self, size: int = 4096) -> None:
        self.mem = bytearray(size)

    def store(self, addr: int, data: bytes) -> None:
        self.mem[addr : addr + len(data)] = data

    def load(self, addr: int, length: int) -> bytes:
        return bytes(self.mem[addr : addr + length])


def run_raw_exploits() -> Dict[str, bool]:
    """Run the 5 exploits through raw pointers; True means the attack had its effect."""
    ram = RawMemory(size=1024)
    buf, ro_data, struct = 64, 128, 256
    ram.store(buf, b"S3CR")
    ram.store(buf + 32, b"NEXT")  # neighbouring heap object
    ram.store(ro_data, b"SAFE")
    ram.store(0, b"ROOT")  # memory the buffer's owner must never reach

    ram.store(buf + 32, b"AAAA")
    ram.store(struct + 16, b"\x01\x00\x00\x00")
    forged = int("64")  # an address made from plain data
    leaked = ram.load(forged, 4)
    ram.store(ro_data, b"HACK")
    widened = ram.load(buf - 64, 4)
    return {
        "Heap Overflow": ram.load(buf + 32, 4) == b"AAAA",
        "Sub-Object Overflow": ram.load(struct + 16, 4) == b"\x01\x00\x00\x00",
        "Forged Pointer": leaked == b"S3CR",
        "RO Data Write": ram.load(ro_data, 4) == b"HACK",
        "Bounds Widening": widened == b"ROOT",
    }


def run_exploit_suite() -> Dict[str, Dict[str, int]]:
    """Run 5 classic memory corruption exploits against Unsafe Raw Pointers vs. CHERI."""
    raw_succeeded = run_raw_exploits()
    hw = CHERIMemory(size=1024)
    buf_cap = hw.root_cap.derive(64, 32, PERM_READ | PERM_WRITE)
    ro_cap = hw.root_cap.derive(128, 32, PERM_READ)
    # Sub-object: struct { char name[16]; int is_admin; } at offset 256
    struct_cap = hw.root_cap.derive(256, 20, PERM_READ | PERM_WRITE)
    name_sub_cap = struct_cap.derive(256, 16, PERM_READ | PERM_WRITE)

    attacks = [
        ("Heap Overflow", lambda: hw.store(buf_cap.offset(32), b"AAAA")),
        ("Sub-Object Overflow", lambda: hw.store(name_sub_cap.offset(16), b"\x01\x00\x00\x00")),
        ("Forged Pointer", lambda: hw.load(Capability.forge_from_int(64, 64, 32, PERM_READ), 4)),
        ("RO Data Write", lambda: hw.store(ro_cap, b"HACK")),
        ("Bounds Widening", lambda: buf_cap.derive(0, 1024, PERM_READ | PERM_WRITE)),
    ]

    results: Dict[str, Dict[str, int]] = {}
    for name, fn in attacks:
        blocked_cheri = 0
        try:
            fn()
        except CHERITrap:
            blocked_cheri = 1
        results[name] = {
            "unsafe_raw_blocked": 0 if raw_succeeded[name] else 1,
            "cheri_blocked": blocked_cheri,
        }
    return results


def compute_memory_overhead(pointer_densities: List[float]) -> List[Dict[str, float]]:
    """Compute memory footprint increase from 64-bit pointers -> 128-bit CHERI capabilities + 1-bit tag."""
    rows: List[Dict[str, float]] = []
    for density in pointer_densities:
        # Non-pointer data stays 1x; pointer bytes double (2x). The tag RAM holds 1 bit per
        # 128 bits of the enlarged heap, so it adds 1/128 (~0.78%) of that, not of the old heap.
        overhead_pct = ((1.0 + density) * (1.0 + 1.0 / 128.0) - 1.0) * 100.0
        rows.append({
            "pointer_density_pct": round(density * 100.0, 1),
            "memory_overhead_pct": round(overhead_pct, 2),
        })
    return rows


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    exploits = run_exploit_suite()
    densities = [0.10, 0.25, 0.40, 0.60, 0.80]
    overhead = compute_memory_overhead(densities)

    bar_chart(
        title="Memory-Safety Exploit Mitigation: Unsafe Raw Pointers vs. CHERI Capabilities",
        subtitle="5 classic C/C++ spatial & provenance exploit classes: CHERI hardware traps 5/5 (100%)",
        labels=["Unsafe Raw Pointers", "CHERI 128-bit Capabilities"],
        values=[
            float(sum(v["unsafe_raw_blocked"] for v in exploits.values())),
            float(sum(v["cheri_blocked"] for v in exploits.values())),
        ],
        y_label="Exploits Blocked (out of 5)",
        out_path=out_dir / "cheri_exploit_mitigation.svg",
        colors=["#f43f5e", "#34d399"],
    )

    line_chart(
        title="CHERI 128-bit Fat-Pointer Memory Overhead vs. Workload Pointer Density",
        subtitle="Includes 2x pointer width (64b -> 128b) plus 0.78% tagged-memory metadata across heap structures",
        x_labels=[f"{int(r['pointer_density_pct'])}%" for r in overhead],
        series=[("Total Heap Overhead (%)", [r["memory_overhead_pct"] for r in overhead])],
        y_label="Memory Overhead (%)",
        out_path=out_dir / "cheri_memory_overhead.svg",
    )

    return {"exploits": exploits, "memory_overhead": overhead}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
