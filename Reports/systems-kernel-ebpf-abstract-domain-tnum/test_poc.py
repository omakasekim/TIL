"""Unit tests for PhD-Y2: Linux Kernel eBPF Verifier `tnum` Abstract Domain."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("sys_ebpf_tnum_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


def concretize_8bit(t: poc.Tnum) -> list[int]:
    return [x for x in range(256) if t.contains(x)]


class TestEbpfTnum(unittest.TestCase):
    def test_exhaustive_8bit_soundness_add_sub_and_or_xor_mul(self) -> None:
        # Test pairs of 8-bit tnums and verify over-approximation soundness:
        # for all x in gamma(a), y in gamma(b): (x op y) mod 256 in gamma(a op# b)
        a = poc.Tnum(value=0b0010_0100, mask=0b0001_0010, bits=8)
        b = poc.Tnum(value=0b0000_1001, mask=0b0000_0110, bits=8)
        ga = concretize_8bit(a)
        gb = concretize_8bit(b)

        cases = [
            (poc.tnum_add(a, b), lambda x, y: (x + y) & 0xFF),
            (poc.tnum_sub(a, b), lambda x, y: (x - y) & 0xFF),
            (poc.tnum_and(a, b), lambda x, y: x & y),
            (poc.tnum_or(a, b), lambda x, y: x | y),
            (poc.tnum_xor(a, b), lambda x, y: x ^ y),
            (poc.tnum_mul(a, b), lambda x, y: (x * y) & 0xFF),
        ]
        for abs_res, concrete_fn in cases:
            for x in ga:
                for y in gb:
                    self.assertTrue(abs_res.contains(concrete_fn(x, y)))

    def test_reduced_product_verifies_safe_and_rejects_oob(self) -> None:
        # Safe: (R1 & 0x0F) | 0x10 -> value in [16, 31], << 2 -> [64, 124] < 128
        safe_ops = [("AND", 0x0F), ("OR", 0x10), ("LSH", 2)]
        safe_tn, st = poc.verify_ebpf_packet_program(safe_ops, packet_len=128, use_tnum=True)
        self.assertTrue(safe_tn)
        self.assertEqual(st.umin, 64)
        self.assertEqual(st.umax, 124)

        # Interval-only cannot prove safety after OR without bit-level tracking!
        safe_int, _ = poc.verify_ebpf_packet_program(safe_ops, packet_len=128, use_tnum=False)
        self.assertFalse(safe_int)

        # Out-of-bounds packet size 100 must be rejected even with tnum!
        safe_oob, _ = poc.verify_ebpf_packet_program(safe_ops, packet_len=100, use_tnum=True)
        self.assertFalse(safe_oob)

    def test_rejects_unsafe_programs_that_wrap_or_set_bits(self) -> None:
        top = 1 << 64
        cases = [
            # R1 = 2^64 - 4 wraps to 0, passes the guard, and ends at 2^64 - 4
            ([("ADD", 4), ("JLT_GUARD", 8), ("ADD", top - 4)], 4),
            # R1 = 3 passes the guard, and 3 | 4 == 7
            ([("JLT_GUARD", 5), ("OR", 4)], 5),
            # -4 is the sign-extended mask 0xFFFF...FFFC, so R1 stays unbounded
            ([("AND", -4)], 8),
        ]
        for ops, packet_len in cases:
            for use_tnum in (True, False):
                safe, _ = poc.verify_ebpf_packet_program(ops, packet_len, use_tnum=use_tnum)
                self.assertFalse(safe, f"{ops} accepted for a packet of {packet_len} bytes")

    def test_verifier_state_covers_every_concrete_run(self) -> None:
        rng = random.Random(6)
        top = 1 << 64
        imms = [1, 2, 3, 4, 7, 8, 0x0F, 0x10, 0x3C, 255, top - 1, top - 4, top - 8]

        def run(ops: list[tuple[str, int]], x: int) -> int | None:
            for op, imm in ops:
                if op == "JLT_GUARD":
                    if x >= imm:
                        return None
                    continue
                x = {
                    "AND": x & imm,
                    "OR": x | imm,
                    "ADD": x + imm,
                    "LSH": x << (imm % 64),
                    "RSH": x >> (imm % 64),
                }[op] % top
            return x

        for _ in range(1500):
            ops = []
            for _ in range(rng.randint(1, 5)):
                op = rng.choice(["AND", "OR", "ADD", "LSH", "RSH", "JLT_GUARD"])
                ops.append((op, rng.choice([1, 2, 3, 60, 63]) if op in ("LSH", "RSH") else rng.choice(imms)))
            states = [poc.verify_ebpf_packet_program(ops, 64, use_tnum=flag)[1] for flag in (True, False)]
            for x in [0, 1, 3, 4, 5, 200, top - 1, top - 4, top - 9, 1 << 62, rng.randrange(top)]:
                out = run(ops, x)
                if out is None:
                    continue
                for st in states:
                    self.assertTrue(st.umin <= out <= st.umax, (ops, x))
                    self.assertTrue(st.tnum.contains(out), (ops, x))

    def test_every_4bit_tnum_pair_is_sound_and_tight(self) -> None:
        all_tnums = [poc.Tnum(v, m, 4) for m in range(16) for v in range(16) if v & m == 0]
        members = {t: [x for x in range(16) if t.contains(x)] for t in all_tnums}
        cases = [
            (poc.tnum_add, lambda x, y: (x + y) & 15),
            (poc.tnum_sub, lambda x, y: (x - y) & 15),
            (poc.tnum_and, lambda x, y: x & y),
            (poc.tnum_or, lambda x, y: x | y),
            (poc.tnum_xor, lambda x, y: x ^ y),
        ]
        rng = random.Random(1)
        pairs = [(rng.choice(all_tnums), rng.choice(all_tnums)) for _ in range(600)]
        for abstract, concrete in cases:
            for a, b in pairs:
                results = {concrete(x, y) for x in members[a] for y in members[b]}
                ones, seen = 15, 0
                for r in results:
                    ones &= r
                    seen |= r
                self.assertEqual(abstract(a, b), poc.Tnum(ones, seen & ~ones, 4))


if __name__ == "__main__":
    unittest.main()
