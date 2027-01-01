# Verifiable Micro-Hypervisor: Stage-2 EPT Isolation & Inter-VM Communication (IVC)

> **Level:** PhD Year 4

## 1. Technical Overview

Confidential-computing micro-hypervisors (modeled on pKVM and SeKVM) remove the untrusted host OS kernel from the Trusted Computing Base (TCB) by enforcing strict physical-page ownership invariants at Stage-2 Extended Page Tables (EPT):

- **Physical Page Ownership State Machine:** Tracks every Host Physical Page (HPA) across three mutually exclusive states: `HOST_OWNED` (mapped exclusively in the Host EPT), `VM_PRIVATE` (unmapped from Host and mapped exclusively in one Guest VM's Stage-2 EPT), and `SHARED_IVC` (explicitly shared ring-buffer page between two consenting VMs).
- **Continuous Formal Invariant Checking:** Verifies three isolation invariants after every hypercall (`hvc_donate_to_vm`, `hvc_reclaim_to_host`, `hvc_share_ivc`): (1) strict confidentiality (no `VM_PRIVATE` HPA is aliased in Host or any other VM's EPT), (2) mandatory zero-on-reclaim scrubbing before returning a private page to the Host, and (3) rejection of Host attempts to map any page it does not own, private or shared. A hypercall that names an unknown VM, or a guest address already in use, is denied and changes nothing.
- **2-Level Stage-2 EPT & Zero-Exit IVC:** Compares uncached 2-level EPT walks against EPT-TLB cached translations, and contrasts steady-state zero-exit shared-page Inter-VM Communication (IVC) against traditional VM-Exit trap-and-copy IPC.

```mermaid
stateDiagram-v2
    [*] --> HOST_OWNED
    HOST_OWNED --> VM_PRIVATE : hvc_donate_to_vm (unmap Host, map Guest)
    VM_PRIVATE --> HOST_OWNED : hvc_reclaim_to_host (unmap Guest, zero-scrub)
    VM_PRIVATE --> SHARED_IVC : hvc_share_ivc (map Peer VM)
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-verifiable-hypervisor-ept-ivc/poc.py
python3 -W error -m unittest discover -s Reports/systems-verifiable-hypervisor-ept-ivc -v
```

---

## 3. Benchmark Results & Visual Analysis

The times are for this Python simulator, where a "trap" is a full invariant check over all 128 pages plus uncached walks. The ratio shows the cost of doing that check for every message, not the cost of a VM exit on a real CPU. Setup: 128 physical pages, 2 isolated Guest VMs, illegal Host remapping attack blocked (`denied_attacks = 1`), and mandatory zero-on-reclaim verified on guest secrets:

- **Stage-2 EPT Translation (2,000 guest memory lookups):** Uncached 2-level EPT walk took **0.164 ms** vs. **0.110 ms** with EPT-TLB caching (**1.49x** speedup).

| Message Count | Zero-Exit IVC (ms) | VM-Exit Trap IPC (ms) | IVC Speedup |
| :--- | ---: | ---: | ---: |
| 50 msgs | **0.022** | 1.091 | **48.7x** |
| 100 msgs | **0.037** | 2.332 | **62.3x** |
| 200 msgs | **0.075** | 4.370 | **58.1x** |
| 400 msgs | **0.155** | 8.448 | **54.4x** |

By transitioning only explicitly designated ring-buffer pages to `SHARED_IVC` while keeping all remaining guest memory strictly `VM_PRIVATE`, steady-state inter-VM messaging avoids per-message hypervisor traps and runs **48.7x–62.3x** faster than trap-and-copy IPC in the simulator without weakening isolation guarantees.

![Hypervisor IVC vs Trap IPC](charts/hypervisor_ivc_vs_trap.svg)

![EPT Walk vs TLB](charts/ept_walk_vs_tlb.svg)
