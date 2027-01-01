#!/usr/bin/env python3
"""Masters-Y1 Module 16: Control-Flow Integrity (CFI), Shadow Stack & ROP Defense.

Implements a call/return execution VM with forward-edge (indirect call) and
backward-edge (return address) enforcement policies:
1. Unprotected: vulnerable to ROP gadget chains and arbitrary indirect-call hijacks.
2. Coarse-Grained CFI: restricts indirect transfers to any valid function entry or
   call-preceded site (blocks misaligned ROP gadgets, misses type-confusion calls).
3. Fine-Grained Forward CFI: restricts indirect calls strictly to functions matching
   the callsite's type signature.
4. Fine-Grained CFI + Hardware Shadow Stack (CET): verifies every `ret` against a
   hardware-isolated shadow return stack, which blocks the whole attack suite below.
   A pointer swapped for another function of the same signature is still accepted.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass(frozen=True)
class FuncMeta:
    name: str
    addr: int
    signature: str
    call_sites: Tuple[int, ...]  # valid return addresses immediately after `call`


@dataclass
class AttackCase:
    name: str
    kind: str  # "rop_mid_gadget" | "rop_call_preceded" | "fwd_wrong_sig" | "fwd_arbitrary"
    target_addr: int
    expected_sig: str = ""
    expected_ret: int = 0


FUNCS: Dict[str, FuncMeta] = {
    "auth_check": FuncMeta("auth_check", 0x1000, "int(char*)", (0x1014, 0x1028)),
    "parse_hdr": FuncMeta("parse_hdr", 0x1100, "int(char*)", (0x1118,)),
    "exec_cmd": FuncMeta("exec_cmd", 0x2000, "void(char*,int)", (0x2010,)),
    "log_event": FuncMeta("log_event", 0x3000, "void(int)", (0x3010,)),
}

VALID_ENTRIES: Set[int] = {f.addr for f in FUNCS.values()}
VALID_CALL_PRECEDED: Set[int] = {a for f in FUNCS.values() for a in f.call_sites}
SIG_MAP: Dict[str, Set[int]] = {}
for _f in FUNCS.values():
    SIG_MAP.setdefault(_f.signature, set()).add(_f.addr)


class ControlFlowViolation(RuntimeError):
    """The active policy refused an indirect call or a return."""


class ControlFlowVM:
    """Call/return machine. Return addresses live on a writable stack the attacker controls."""

    def __init__(self, policy: str) -> None:
        if policy not in ("unprotected", "coarse_cfi", "fine_fwd_cfi", "fine_cfi_shadow_stack"):
            raise ValueError(f"Unknown policy: {policy}")
        self.policy = policy
        self.stack: List[int] = []
        self.shadow: List[int] = []
        self.pc = 0

    def call(self, target: int, return_addr: int) -> None:
        """Direct call: push the return address (also on the shadow stack, if there is one)."""
        self.stack.append(return_addr)
        if self.policy == "fine_cfi_shadow_stack":
            self.shadow.append(return_addr)
        self.pc = target

    def smash_return(self, addr: int) -> None:
        """Memory corruption: overwrite the saved return address. The shadow copy is out of reach."""
        self.stack[-1] = addr

    def ret(self) -> None:
        target = self.stack.pop()
        if self.policy in ("coarse_cfi", "fine_fwd_cfi"):
            # Forward-only fine CFI still uses coarse call-preceded checks on RET
            if target not in VALID_CALL_PRECEDED:
                raise ControlFlowViolation(f"return to {target:#x}: not call-preceded")
        elif self.policy == "fine_cfi_shadow_stack":
            if target != self.shadow.pop():
                raise ControlFlowViolation(f"return to {target:#x}: shadow stack mismatch")
        self.pc = target

    def indirect_call(self, target: int, signature: str) -> None:
        if self.policy == "coarse_cfi" and target not in VALID_ENTRIES:
            raise ControlFlowViolation(f"indirect call to {target:#x}: not a function entry")
        if self.policy in ("fine_fwd_cfi", "fine_cfi_shadow_stack"):
            if target not in SIG_MAP.get(signature, set()):
                raise ControlFlowViolation(f"indirect call to {target:#x}: signature mismatch")
        self.pc = target


def evaluate_policy(policy: str, attack: AttackCase) -> bool:
    """Run the attack on the VM. Return True if the defense policy BLOCKS it."""
    vm = ControlFlowVM(policy)
    try:
        if attack.kind in ("rop_mid_gadget", "rop_call_preceded"):
            vm.call(FUNCS["auth_check"].addr, attack.expected_ret)
            vm.smash_return(attack.target_addr)
            vm.ret()
        else:
            vm.indirect_call(attack.target_addr, attack.expected_sig)
    except ControlFlowViolation:
        return True
    return vm.pc != attack.target_addr


def build_attack_suite() -> List[AttackCase]:
    """20 representative control-flow hijacking payloads across 4 attack classes."""
    suite: List[AttackCase] = []
    # 5 misaligned mid-instruction ROP gadgets (e.g., pop rdi; ret at 0x1007)
    for i in range(5):
        suite.append(AttackCase(f"rop_mid_{i}", "rop_mid_gadget", 0x1007 + i * 4, expected_ret=0x1014))
    # 5 call-preceded ROP / cross-function return hijacks (returns to a DIFFERENT valid callsite)
    for i in range(5):
        suite.append(AttackCase(f"rop_call_site_{i}", "rop_call_preceded", 0x2010, expected_ret=0x1014))
    # 5 forward-edge type-confusion hijacks (calls exec_cmd via int(char*) function pointer)
    for i in range(5):
        suite.append(AttackCase(f"fwd_wrong_sig_{i}", "fwd_wrong_sig", 0x2000, expected_sig="int(char*)"))
    # 5 arbitrary forward-edge jumps into mid-function shellcode/gadgets
    for i in range(5):
        suite.append(AttackCase(f"fwd_arb_{i}", "fwd_arbitrary", 0x2005 + i * 2, expected_sig="int(char*)"))
    return suite


def simulate_runtime_overhead(policy: str, total_ops: int = 20_000) -> Dict[str, float]:
    """Model cycle overhead across three workload mixes: leaf-heavy, virtual-call, recursive."""
    # Per-event cycle cost (Intel CET / LLVM-CFI hardware & software models):
    # - coarse_cfi: 2 cycles on indirect call, 3 cycles on ret
    # - fine_fwd_cfi: 4 cycles on indirect call (type-tag check), 3 cycles on ret
    # - fine_cfi_shadow_stack: 4 cycles on indirect call, 1.5 cycles on hardware CET shadow stack
    costs = {
        "unprotected": (0.0, 0.0),
        "coarse_cfi": (2.0, 3.0),
        "fine_fwd_cfi": (4.0, 3.0),
        "fine_cfi_shadow_stack": (4.0, 1.5),
    }
    icall_c, ret_c = costs[policy]

    workloads = {
        "leaf_compute": (0.01, 0.02),     # 1% icall, 2% ret
        "virtual_dispatch": (0.12, 0.14), # 12% icall, 14% ret
        "deep_recursion": (0.02, 0.25),   # 2% icall, 25% ret
    }
    base_cycles_per_op = 10.0
    out: Dict[str, float] = {}
    for name, (p_icall, p_ret) in workloads.items():
        extra = total_ops * (p_icall * icall_c + p_ret * ret_c)
        base = total_ops * base_cycles_per_op
        out[name] = round((extra / base) * 100.0, 2)
    return out


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    suite = build_attack_suite()
    policies = ["unprotected", "coarse_cfi", "fine_fwd_cfi", "fine_cfi_shadow_stack"]
    labels = ["Unprotected", "Coarse CFI", "Fine Forward CFI", "Fine CFI + Shadow Stack"]

    mitigation_pcts: List[float] = []
    mitigation_table: Dict[str, float] = {}
    for pol in policies:
        blocked = sum(1 for a in suite if evaluate_policy(pol, a))
        pct = round(blocked / len(suite) * 100.0, 1)
        mitigation_pcts.append(pct)
        mitigation_table[pol] = pct

    bar_chart(
        title="Control-Flow Hijack Mitigation Rate (20-Payload ROP + JOP Suite)",
        subtitle="Only Fine-Grained Forward CFI + Hardware Shadow Stack blocks 100% of attacks",
        labels=labels,
        values=mitigation_pcts,
        y_label="Attacks Blocked (%)",
        out_path=out_dir / "cfi_attack_mitigation.svg",
        colors=["#f43f5e", "#f59e0b", "#38bdf8", "#34d399"],
    )

    overhead_by_pol = {pol: simulate_runtime_overhead(pol) for pol in policies[1:]}
    grouped_bar_chart(
        title="Runtime Cycle Overhead Across Workload Profiles (%)",
        subtitle="Hardware Shadow Stack (CET) lowers return-check overhead vs. software coarse checks",
        categories=["Leaf Compute", "Virtual Dispatch", "Deep Recursion"],
        series=[
            ("Coarse CFI (%)", [overhead_by_pol["coarse_cfi"][k] for k in ("leaf_compute", "virtual_dispatch", "deep_recursion")]),
            ("Fine Fwd CFI (%)", [overhead_by_pol["fine_fwd_cfi"][k] for k in ("leaf_compute", "virtual_dispatch", "deep_recursion")]),
            ("Fine CFI + Shadow Stack (%)", [overhead_by_pol["fine_cfi_shadow_stack"][k] for k in ("leaf_compute", "virtual_dispatch", "deep_recursion")]),
        ],
        y_label="Cycle Overhead (%)",
        out_path=out_dir / "cfi_overhead.svg",
    )

    return {
        "attack_mitigation_pct": mitigation_table,
        "runtime_overhead_pct": overhead_by_pol,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
