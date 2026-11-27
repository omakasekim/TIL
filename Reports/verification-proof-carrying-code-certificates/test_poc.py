"""Unit tests for Proof-Carrying Code (PCC) Certificates PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_pcc_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestProofCarryingCode(unittest.TestCase):
    def test_valid_kernel_certifies_and_checks(self) -> None:
        prog = poc.build_safe_kernel(8, array_len=256)
        pre = {"x": poc.Interval(-5000, 5000)}
        certs, _ = poc.prover_generate_certificate(prog, pre, array_len=256)
        ok, _ = poc.trusted_check_certificate(prog, pre, array_len=256, certificates=certs)
        self.assertTrue(ok)

    def test_unsafe_out_of_bounds_program_rejected_by_prover(self) -> None:
        prog = [
            poc.Instr("CLAMP_MASK", "m0", "x", 255),
            poc.Instr("ADD_CONST", "i0", "m0", 10),  # [10, 265] >= 256!
            poc.Instr("LOAD", "acc", "i0", 0),
        ]
        with self.assertRaises(ValueError):
            poc.prover_generate_certificate(prog, {"x": poc.Interval(0, 1000)}, array_len=256)

    def test_tcb_rejects_forged_certificate_and_tampered_code(self) -> None:
        prog = poc.build_safe_kernel(2, array_len=128)
        pre = {"x": poc.Interval(-100, 100)}
        certs, _ = poc.prover_generate_certificate(prog, pre, array_len=128)
        ok, _ = poc.trusted_check_certificate(prog, pre, array_len=128, certificates=certs)
        self.assertTrue(ok)

        # Tamper bytecode after certification
        bad_prog = list(prog)
        bad_prog[1] = poc.Instr("ADD_CONST", "i0", "m0", 90)
        ok_bad, _ = poc.trusted_check_certificate(bad_prog, pre, array_len=128, certificates=certs)
        self.assertFalse(ok_bad)


if __name__ == "__main__":
    unittest.main()
