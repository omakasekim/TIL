#!/usr/bin/env python3
"""Verifiable Micro-Hypervisor: 2-Stage EPT Isolation & Inter-VM Communication (IVC).

Implements from scratch using only Python's standard library:
1. Physical Page Ownership State Machine (pKVM / SeKVM-style) tracking every
   Host Physical Page (HPA) across states:
   - `HOST_OWNED`: mapped exclusively in Host EPT
   - `VM_PRIVATE`: mapped exclusively in one Guest VM's Stage-2 EPT (unmapped from Host)
   - `SHARED_IVC`: explicitly shared ring-buffer page between two VMs
2. Formal Isolation Invariant Checker verified after EVERY hypercall (`donate`,
   `reclaim`, `share_ivc`):
   - Invariant 1 (Confidentiality): No `VM_PRIVATE` HPA is mapped in Host or any other VM's EPT.
   - Invariant 2 (Zero-on-Reclaim): Reclaiming a `VM_PRIVATE` page scrubs all bytes to 0.
   - Invariant 3 (No Unauthorized Aliasing): Host attempts to map a private or shared HPA are denied.
3. Inter-VM Communication (IVC) through `SHARED_IVC` pages vs.
   traditional VM-Exit trap-and-copy IPC, plus 2-level EPT walk latency with/without EPT-TLB.
"""

from __future__ import annotations

import json
import random
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

PAGE_SIZE = 64  # Simulated 64-byte pages for fast byte-level scrubbing verification


@dataclass
class PageMeta:
    hpa: int
    state: str  # "HOST_OWNED", "VM_PRIVATE", "SHARED_IVC"
    owner: int  # 0 = Host, >0 = VM ID
    shared_with: Set[int] = field(default_factory=set)
    data: bytearray = field(default_factory=lambda: bytearray(PAGE_SIZE))


class Stage2EPT:
    """2-level Stage-2 Extended Page Table (GPA -> HPA) with optional EPT-TLB."""

    def __init__(self, vm_id: int) -> None:
        self.vm_id = vm_id
        # 2-level radix: l1[gpa >> 4][gpa & 0xF] = hpa
        self.l1: Dict[int, Dict[int, int]] = {}
        self.tlb: Dict[int, int] = {}
        self.tlb_hits = 0
        self.page_walks = 0

    def map_page(self, gpa: int, hpa: int) -> None:
        top, low = gpa >> 4, gpa & 0xF
        self.l1.setdefault(top, {})[low] = hpa
        self.tlb.pop(gpa, None)

    def unmap_page(self, gpa: int) -> Optional[int]:
        top, low = gpa >> 4, gpa & 0xF
        self.tlb.pop(gpa, None)
        if top in self.l1 and low in self.l1[top]:
            return self.l1[top].pop(low)
        return None

    def is_mapped(self, gpa: int) -> bool:
        return (gpa & 0xF) in self.l1.get(gpa >> 4, {})

    def all_mapped_hpas(self) -> Set[int]:
        out: Set[int] = set()
        for sub in self.l1.values():
            out.update(sub.values())
        return out

    def translate(self, gpa: int, use_tlb: bool = True) -> Optional[int]:
        if use_tlb and gpa in self.tlb:
            self.tlb_hits += 1
            return self.tlb[gpa]
        self.page_walks += 1
        top, low = gpa >> 4, gpa & 0xF
        hpa = self.l1.get(top, {}).get(low)
        if hpa is not None and use_tlb:
            self.tlb[gpa] = hpa
        return hpa


class VerifiableHypervisor:
    """Micro-hypervisor enforcing strict Stage-2 EPT isolation invariants."""

    def __init__(self, num_pages: int = 128) -> None:
        self.pages: Dict[int, PageMeta] = {hpa: PageMeta(hpa, "HOST_OWNED", 0) for hpa in range(num_pages)}
        self.epts: Dict[int, Stage2EPT] = {0: Stage2EPT(0)}  # 0 = Host
        for hpa in range(num_pages):
            self.epts[0].map_page(hpa, hpa)
        self.denied_attacks = 0

    def create_vm(self, vm_id: int) -> None:
        assert vm_id > 0 and vm_id not in self.epts
        self.epts[vm_id] = Stage2EPT(vm_id)

    def _can_map_into(self, vm_id: int, gpa: int) -> bool:
        """Only an existing guest VM may receive a page, and never over one it already has."""
        return vm_id > 0 and vm_id in self.epts and not self.epts[vm_id].is_mapped(gpa)

    def hvc_donate_to_vm(self, hpa: int, vm_id: int, guest_gpa: int) -> bool:
        """Donate a HOST_OWNED page exclusively to `vm_id` as VM_PRIVATE."""
        meta = self.pages[hpa]
        if meta.state != "HOST_OWNED" or meta.owner != 0 or not self._can_map_into(vm_id, guest_gpa):
            self.denied_attacks += 1
            return False
        self.epts[0].unmap_page(hpa)
        meta.state = "VM_PRIVATE"
        meta.owner = vm_id
        self.epts[vm_id].map_page(guest_gpa, hpa)
        self.verify_invariants()
        return True

    def hvc_reclaim_to_host(self, vm_id: int, guest_gpa: int) -> bool:
        """Reclaim a VM_PRIVATE page back to Host with mandatory zero-scrubbing."""
        hpa = self.epts[vm_id].translate(guest_gpa, use_tlb=False)
        if hpa is None:
            self.denied_attacks += 1
            return False
        meta = self.pages[hpa]
        if meta.state != "VM_PRIVATE" or meta.owner != vm_id:
            self.denied_attacks += 1
            return False
        self.epts[vm_id].unmap_page(guest_gpa)
        # Mandatory zero-on-reclaim prevents confidential guest data leakage
        for i in range(PAGE_SIZE):
            meta.data[i] = 0
        meta.state = "HOST_OWNED"
        meta.owner = 0
        self.epts[0].map_page(hpa, hpa)
        self.verify_invariants()
        return True

    def hvc_share_ivc(self, src_vm: int, src_gpa: int, dst_vm: int, dst_gpa: int) -> bool:
        """Explicitly transition a VM_PRIVATE page to SHARED_IVC between src_vm and dst_vm."""
        hpa = self.epts[src_vm].translate(src_gpa, use_tlb=False)
        if hpa is None:
            self.denied_attacks += 1
            return False
        meta = self.pages[hpa]
        if meta.state != "VM_PRIVATE" or meta.owner != src_vm or dst_vm == src_vm:
            self.denied_attacks += 1
            return False
        if not self._can_map_into(dst_vm, dst_gpa):
            self.denied_attacks += 1
            return False
        meta.state = "SHARED_IVC"
        meta.shared_with = {src_vm, dst_vm}
        self.epts[dst_vm].map_page(dst_gpa, hpa)
        self.verify_invariants()
        return True

    def attempt_host_illegal_map(self, hpa: int) -> bool:
        """Simulate a compromised Host kernel trying to map a guest page, private or shared."""
        meta = self.pages[hpa]
        if meta.state != "HOST_OWNED":
            self.denied_attacks += 1
            return False
        return True

    def vm_write(self, vm_id: int, gpa: int, payload: bytes, use_tlb: bool = True) -> bool:
        hpa = self.epts[vm_id].translate(gpa, use_tlb=use_tlb)
        if hpa is None:
            self.denied_attacks += 1
            return False
        n = min(len(payload), PAGE_SIZE)
        self.pages[hpa].data[:n] = payload[:n]
        return True

    def vm_read(self, vm_id: int, gpa: int, nbytes: int, use_tlb: bool = True) -> Optional[bytes]:
        hpa = self.epts[vm_id].translate(gpa, use_tlb=use_tlb)
        if hpa is None:
            return None
        return bytes(self.pages[hpa].data[:nbytes])

    def verify_invariants(self) -> None:
        """Formally check all isolation invariants across every page and every EPT."""
        ept_maps = {vid: ept.all_mapped_hpas() for vid, ept in self.epts.items()}
        for hpa, meta in self.pages.items():
            mapped_in = {vid for vid, hpas in ept_maps.items() if hpa in hpas}
            if meta.state == "HOST_OWNED":
                assert mapped_in == {0}, f"HOST_OWNED page {hpa} leaked to {mapped_in}"
            elif meta.state == "VM_PRIVATE":
                assert mapped_in == {meta.owner}, f"VM_PRIVATE page {hpa} aliased in {mapped_in}"
            elif meta.state == "SHARED_IVC":
                assert mapped_in == meta.shared_with, f"SHARED_IVC page {hpa} mapped outside {meta.shared_with}"


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    hyp = VerifiableHypervisor(num_pages=128)
    hyp.create_vm(1)
    hyp.create_vm(2)

    # Donate 16 private pages to VM1 and 16 to VM2
    for i in range(16):
        assert hyp.hvc_donate_to_vm(i, 1, guest_gpa=i)
        assert hyp.hvc_donate_to_vm(16 + i, 2, guest_gpa=i)

    # Write confidential secret into VM1 private page 0, verify Host illegal map denied, then reclaim & verify scrubbed
    assert hyp.vm_write(1, 0, b"TOP_SECRET_GUEST_KEY_2026")
    assert not hyp.attempt_host_illegal_map(0)
    assert hyp.hvc_reclaim_to_host(1, 0)
    assert all(b == 0 for b in hyp.pages[0].data)

    # Set up IVC shared page between VM1 (gpa=1) and VM2 (gpa=100)
    assert hyp.hvc_share_ivc(1, 1, 2, 100)

    # Benchmark 1: Stage-2 EPT translation (2,000 lookups with vs. without EPT-TLB)
    addrs = [rng.randrange(1, 16) for _ in range(2000)]
    t0 = time.perf_counter()
    for a in addrs:
        hyp.epts[1].translate(a, use_tlb=False)
    walk_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    for a in addrs:
        hyp.epts[1].translate(a, use_tlb=True)
    tlb_ms = (time.perf_counter() - t0) * 1000.0

    # Benchmark 2: IVC shared-memory messaging vs. Trap-and-Copy VM-Exit IPC across message counts
    msg_counts = [50, 100, 200, 400]
    ipc_rows: List[Dict[str, object]] = []
    payload = b"X" * 32
    for cnt in msg_counts:
        # Shared-memory IVC (no hypervisor trap on steady-state ring write/read)
        t0 = time.perf_counter()
        for _ in range(cnt):
            hyp.vm_write(1, 1, payload, use_tlb=True)
            got = hyp.vm_read(2, 100, 32, use_tlb=True)
            assert got == payload
        ivc_ms = (time.perf_counter() - t0) * 1000.0

        # Trap-and-copy IPC (triggers hypervisor invariant check + uncached EPT walk per message)
        t0 = time.perf_counter()
        for _ in range(cnt):
            hyp.verify_invariants()
            hyp.vm_write(1, 1, payload, use_tlb=False)
            got = hyp.vm_read(2, 100, 32, use_tlb=False)
            assert got == payload
        trap_ms = (time.perf_counter() - t0) * 1000.0

        ipc_rows.append(
            {
                "messages": cnt,
                "ivc_ms": round(ivc_ms, 3),
                "trap_ipc_ms": round(trap_ms, 3),
                "speedup": round(trap_ms / max(ivc_ms, 1e-6), 1),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Inter-VM Communication: Shared-Page IVC vs. VM-Exit Trap IPC",
        subtitle="Zero-exit IVC ring transfers over verified SHARED_IVC pages",
        categories=[f"{r['messages']} msgs" for r in ipc_rows],
        series=[
            ("VM-Exit Trap IPC (ms)", [float(r["trap_ipc_ms"]) for r in ipc_rows]),
            ("Zero-Exit IVC (ms)", [float(r["ivc_ms"]) for r in ipc_rows]),
        ],
        y_label="Total Time (ms)",
        out_path=charts_dir / "hypervisor_ivc_vs_trap.svg",
    )

    bar_chart(
        title="Stage-2 EPT Translation Overhead (2,000 Guest Memory Lookups)",
        subtitle="2-level EPT page table walk vs. EPT-TLB hit latency",
        labels=["Uncached 2-Level EPT Walk", "EPT-TLB Cached"],
        values=[round(walk_ms, 3), round(tlb_ms, 3)],
        y_label="Time (ms)",
        out_path=charts_dir / "ept_walk_vs_tlb.svg",
    )

    return {
        "ept_walk_ms": round(walk_ms, 3),
        "ept_tlb_ms": round(tlb_ms, 3),
        "denied_attacks": hyp.denied_attacks,
        "zero_on_reclaim_verified": True,
        "ipc_benchmarks": ipc_rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
