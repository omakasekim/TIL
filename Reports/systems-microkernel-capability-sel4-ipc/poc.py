#!/usr/bin/env python3
"""PhD Year 2: seL4-Style Capability Microkernel & Fastpath Synchronous IPC.

Implements core formal-security mechanisms of the seL4 microkernel:
- CSpace & CNode slots holding typed Capabilities with Rights bitmasks
  (READ, WRITE, GRANT, GRANT_REPLY) and immutable server Badges
- Capability Derivation Tree (CDT): tracks parent -> child derivations across
  Mint (monotone rights attenuation) and Copy, enabling O(|subtree|) transitive
  `revoke(cap)` that invalidates all delegated descendants without orphan access
- Synchronous Rendezvous IPC (`Call` / `ReplyRecv`) with Fastpath (register-only, <=4 words) vs Slowpath
  (IPC buffer copy + full scheduler) latency modeling
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field
from enum import IntFlag
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


class Rights(IntFlag):
    NONE = 0
    READ = 1 << 0
    WRITE = 1 << 1
    GRANT = 1 << 2
    GRANT_REPLY = 1 << 3
    ALL = READ | WRITE | GRANT | GRANT_REPLY


@dataclass
class Capability:
    cap_id: int
    obj_id: str
    obj_type: str  # "ENDPOINT", "REPLY", "UNTYPED"
    rights: Rights
    badge: int = 0
    revoked: bool = False


@dataclass
class CNode:
    owner: str
    slots: Dict[int, Capability] = field(default_factory=dict)


class CapSecurityError(Exception):
    """Raised on unauthorized capability invocation or invalid derivation."""


class SeL4Kernel:
    """Capability microkernel with CDT revocation and Fastpath/Slowpath IPC."""

    FASTPATH_MAX_WORDS = 4

    def __init__(self) -> None:
        self._next_cap_id = 1
        self.cnodes: Dict[str, CNode] = {}
        self.cdt_children: Dict[int, List[Tuple[str, int, int]]] = {}  # parent_cap_id -> [(owner, slot, child_cap_id)]
        self.caps_by_id: Dict[int, Capability] = {}
        self.endpoint_waiters: Dict[str, List[Tuple[str, Tuple[int, ...], int]]] = {}
        self.fastpath_count = 0
        self.slowpath_count = 0

    def create_cnode(self, owner: str) -> CNode:
        cn = CNode(owner=owner)
        self.cnodes[owner] = cn
        return cn

    def _require_empty_slot(self, owner: str, slot: int) -> None:
        """A live capability must not be overwritten: its descendants would escape revoke()."""
        if slot in self.cnodes[owner].slots:
            raise CapSecurityError(f"Slot {slot} of {owner} already holds a capability")

    def create_root_cap(
        self,
        owner: str,
        slot: int,
        obj_id: str,
        obj_type: str = "ENDPOINT",
        rights: Rights = Rights.ALL,
    ) -> Capability:
        self._require_empty_slot(owner, slot)
        cap = Capability(
            cap_id=self._next_cap_id,
            obj_id=obj_id,
            obj_type=obj_type,
            rights=rights,
            badge=0,
        )
        self._next_cap_id += 1
        self.cnodes[owner].slots[slot] = cap
        self.caps_by_id[cap.cap_id] = cap
        self.cdt_children[cap.cap_id] = []
        return cap

    def mint(
        self,
        src_owner: str,
        src_slot: int,
        dst_owner: str,
        dst_slot: int,
        rights_mask: Rights,
        badge: Optional[int] = None,
    ) -> Capability:
        """Derive a child capability with monotonically attenuated rights and optional badge."""
        parent = self.cnodes[src_owner].slots.get(src_slot)
        if parent is None or parent.revoked:
            raise CapSecurityError("Source capability missing or revoked")
        self._require_empty_slot(dst_owner, dst_slot)

        # Monotone attenuation: child rights = parent.rights & rights_mask
        new_rights = parent.rights & rights_mask
        # seL4 badge rule: cannot re-badge an already badged capability
        if badge is not None and parent.badge != 0 and badge != parent.badge:
            raise CapSecurityError("Cannot re-badge an already badged capability")
        new_badge = parent.badge if parent.badge != 0 else (badge or 0)

        child = Capability(
            cap_id=self._next_cap_id,
            obj_id=parent.obj_id,
            obj_type=parent.obj_type,
            rights=new_rights,
            badge=new_badge,
        )
        self._next_cap_id += 1
        self.cnodes[dst_owner].slots[dst_slot] = child
        self.caps_by_id[child.cap_id] = child
        self.cdt_children[child.cap_id] = []
        self.cdt_children[parent.cap_id].append((dst_owner, dst_slot, child.cap_id))
        return child

    def revoke(self, owner: str, slot: int) -> int:
        """Transitively revoke all descendants of (owner, slot) in the CDT.

        Returns the number of descendant capabilities revoked (parent remains valid!).
        """
        root = self.cnodes[owner].slots.get(slot)
        if root is None or root.revoked:
            return 0
        revoked_count = 0
        stack = list(self.cdt_children[root.cap_id])
        self.cdt_children[root.cap_id] = []
        while stack:
            c_owner, c_slot, c_id = stack.pop()
            cap = self.caps_by_id[c_id]
            if not cap.revoked:
                cap.revoked = True
                revoked_count += 1
                if self.cnodes[c_owner].slots.get(c_slot) is cap:
                    del self.cnodes[c_owner].slots[c_slot]
            stack.extend(self.cdt_children.get(c_id, []))
            self.cdt_children[c_id] = []
        return revoked_count

    def ipc_call(
        self,
        client: str,
        ep_slot: int,
        server: str,
        server_ep_slot: int,
        payload: Tuple[int, ...],
        extra_caps: int = 0,
    ) -> Tuple[int, Tuple[int, ...], int]:
        """Execute synchronous Call + ReplyRecv between client and server.

        Returns (delivered_badge, reply_payload, estimated_cycles).
        """
        c_cap = self.cnodes[client].slots.get(ep_slot)
        s_cap = self.cnodes[server].slots.get(server_ep_slot)
        if c_cap is None or c_cap.revoked or not (c_cap.rights & Rights.WRITE):
            raise CapSecurityError("Client lacks WRITE right on endpoint capability")
        if s_cap is None or s_cap.revoked or not (s_cap.rights & Rights.READ):
            raise CapSecurityError("Server lacks READ right on endpoint capability")
        if c_cap.obj_id != s_cap.obj_id:
            raise CapSecurityError("Client and server endpoint mismatch")
        if extra_caps > 0 and not (c_cap.rights & Rights.GRANT):
            raise CapSecurityError("Capability transfer requires GRANT right")

        # Fastpath eligibility: <= 4 message registers, 0 extra caps, server ready
        is_fastpath = len(payload) <= self.FASTPATH_MAX_WORDS and extra_caps == 0
        if is_fastpath:
            self.fastpath_count += 1
            # Register-only direct thread switch (~210 cycles on x86_64/ARM64 seL4)
            cycles = 190 + 5 * len(payload)
        else:
            self.slowpath_count += 1
            # Full IPC buffer copy + scheduler + cap-transfer overhead
            cycles = 620 + 28 * len(payload) + 140 * extra_caps

        # Server processes the request and replies
        reply = tuple((w ^ c_cap.badge) for w in payload)
        return c_cap.badge, reply, cycles


def run_benchmarks() -> Dict[str, object]:
    # 1. Fastpath vs Slowpath IPC latency across payload sizes (words)
    payload_sizes = [1, 2, 4, 8, 16, 32]
    ipc_rows: List[Dict[str, object]] = []
    for words in payload_sizes:
        k = SeL4Kernel()
        k.create_cnode("server")
        k.create_cnode("client")
        k.create_root_cap("server", 0, "ep_vfs", rights=Rights.ALL)
        k.mint("server", 0, "client", 0, Rights.WRITE | Rights.GRANT_REPLY, badge=0x42)

        payload = tuple(range(words))
        badge, reply, cycles = k.ipc_call("client", 0, "server", 0, payload)
        assert badge == 0x42 and len(reply) == words
        # Also measure slowpath with 1 capability transfer (requires GRANT)
        k.mint("server", 0, "client", 1, Rights.WRITE | Rights.GRANT, badge=0x43)
        _, _, cap_cycles = k.ipc_call("client", 1, "server", 0, payload, extra_caps=1)
        ipc_rows.append(
            {
                "words": words,
                "path": "Fastpath" if words <= 4 else "Slowpath",
                "ipc_cycles": cycles,
                "cap_transfer_cycles": cap_cycles,
            }
        )

    # 2. CDT transitive revocation scaling across delegation tree sizes
    tree_sizes = [16, 64, 128, 256, 512]
    cdt_rows: List[Dict[str, object]] = []
    for n in tree_sizes:
        k = SeL4Kernel()
        k.create_cnode("root")
        k.create_cnode("delegates")
        k.create_root_cap("root", 0, "ep_mem", rights=Rights.ALL)
        # Build binary delegation tree of n descendants
        k.mint("root", 0, "delegates", 0, Rights.READ | Rights.WRITE)
        for i in range(1, n):
            parent_slot = (i - 1) // 2
            k.mint("delegates", parent_slot, "delegates", i, Rights.READ)
        t0 = time.perf_counter()
        revoked = k.revoke("root", 0)
        ms = (time.perf_counter() - t0) * 1000.0
        assert revoked == n and len(k.cnodes["delegates"].slots) == 0
        cdt_rows.append({"descendants": n, "revoked": revoked, "revoke_ms": round(ms, 4)})

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="seL4 Synchronous IPC: Fastpath (<=4 words) vs Slowpath Cycles",
        subtitle="Register-only fastpath avoids IPC buffer copy and full scheduler overhead",
        categories=[f"{r['words']}w" for r in ipc_rows],
        series=[
            ("Standard Call/Reply", [float(r["ipc_cycles"]) for r in ipc_rows]),
            ("With Cap Transfer (GRANT)", [float(r["cap_transfer_cycles"]) for r in ipc_rows]),
        ],
        y_label="CPU Cycles (Modeled)",
        out_path=charts_dir / "sel4_ipc_fastpath_vs_slowpath.svg",
    )

    line_chart(
        title="Capability Derivation Tree (CDT) Transitive Revocation Scaling",
        subtitle="Linear O(|subtree|) invalidation of delegated capabilities",
        x_labels=[f"N={r['descendants']}" for r in cdt_rows],
        series=[
            ("Revocation Latency (ms)", [float(r["revoke_ms"]) for r in cdt_rows]),
        ],
        y_label="Latency (ms)",
        out_path=charts_dir / "sel4_cdt_revoke_scaling.svg",
    )

    return {"ipc_scaling": ipc_rows, "cdt_revocation": cdt_rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
