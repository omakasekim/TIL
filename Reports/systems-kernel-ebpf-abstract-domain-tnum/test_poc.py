"""Unit tests for PhD-Y2: Linux Kernel eBPF Verifier `tnum` Abstract Domain."""

from __future__ import annotations

import importlib.util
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


if __name__ == "__main__":
    unittest.main()
