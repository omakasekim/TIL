# Linux Kernel eBPF Verifier Abstract Domain (`tnum` + Interval Product)

> **Level:** PhD Year 2

## 1. Technical Overview

The Linux kernel eBPF verifier must statically prove memory safety of untrusted bytecode in microseconds without false negatives. At its core is a **reduced product** combining two abstract domains:

- **Tristate Numbers (`tnum`):** A pair `(value, mask)` with invariant `value & mask == 0`, concretizing to $\{x \in [0, 2^{64}-1] : (x \land \neg\text{mask}) = \text{value}\}$. Exact bit-level transfer functions (`tnum_add` with ripple-carry uncertainty propagation, `tnum_sub`, `tnum_and`, `tnum_or`, `tnum_xor`, `tnum_lshift`, `tnum_rshift`, `tnum_mul`) track alignment and known bits across bitwise idioms.
- **Reduced Product (`RegState.sync`):** Intersects unsigned intervals `[umin, umax]` with `tnum` bounds (`tnum_range` and `tnum_intersect`) after every instruction and branch guard. On idioms like `(R1 & 0x0F) | 0x10 << 2`, an interval-only verifier loses the upper bound after `OR` ($2^{64}-1$, rejecting a safe program), whereas the `tnum`+interval product proves `umax = 124 < 128`!

```mermaid
flowchart LR
    In["Unknown 64-bit Register R1 (mask=0xFFFF...FFFF)"] --> Op["eBPF Bitwise / Arithmetic Transfer Function"]
    Op --> TN["Tnum Transfer (tnum_add / tnum_and / tnum_or / tnum_lshift)"]
    Op --> IV["Interval Transfer ([umin, umax])"]
    TN --> Sync["Reduced Product Refinement (sync: tnum <-> interval)"]
    IV --> Sync
    Sync --> Safe{"umax < packet_len?"}
    Safe -->|"Yes"| Accept["Accept Safe Packet Access"]
    Safe -->|"No"| Reject["Reject Potential OOB"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-kernel-ebpf-abstract-domain-tnum/poc.py
python3 -W error -m unittest discover -s Reports/systems-kernel-ebpf-abstract-domain-tnum -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Packet Offset Verification: Interval-Only vs `tnum` + Interval Reduced Product

| eBPF Program | Packet Len | Interval-Only `umax` | `tnum`+Interval `umax` | Unknown Bits | Interval Verified | `tnum` Verified |
| :--- | ---: | ---: | ---: | ---: | :---: | :---: |
| `Align4+Off` | 68 | 64 | 64 | 5 | True | True |
| `Mask+Or+Shift` | 128 | $2^{64}-1$ | 124 | 4 | **False** | **True** |
| `HdrLen*4` | 78 | 74 | 74 | 5 | True | True |
| `Branch+Mask` | 36 | 32 | 32 | 3 | True | True |
| `ShiftDown+Add` | 35 | 33 | 33 | 6 | True | True |

![eBPF Tnum Precision](charts/ebpf_tnum_precision.svg)

![eBPF Remaining Unknown Bits](charts/ebpf_verifier_states.svg)
