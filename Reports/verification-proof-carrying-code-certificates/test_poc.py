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

    def test_tcb_rejects_proof_about_an_overwritten_register(self) -> None:
        # The index is masked first, then replaced by 1000. A certificate that quotes the
        # stale mask instruction must not license the out-of-bounds LOAD.
        prog = [
            poc.Instr("CLAMP_MASK", "i", "x", 63),
            poc.Instr("CONST", "i", "", 1000),
            poc.Instr("LOAD", "acc", "i", 0),
        ]
        pre = {"x": poc.Interval(0, 5000)}
        stale = poc.ProofNode(
            "RULE_MASK", "i", poc.Interval(0, 63), (poc.ProofNode("AXIOM_PARAM", "x", pre["x"]),), "pc=0:&63"
        )
        cert = poc.ProofNode("RULE_BOUNDS_OK", "i", poc.Interval(0, 63), (stale,), "pc=2:len=256")
        ok, _ = poc.trusted_check_certificate(prog, pre, array_len=256, certificates=[cert])
        self.assertFalse(ok)
        with self.assertRaises(ValueError):
            poc.prover_generate_certificate(prog, pre, array_len=256)

    def test_loaded_value_is_not_assumed_to_keep_the_old_interval(self) -> None:
        # r is 5, then receives an unknown array element, then is used as an index.
        prog = [
            poc.Instr("CONST", "r", "", 5),
            poc.Instr("LOAD", "r", "r", 0),
            poc.Instr("LOAD", "acc", "r", 0),
        ]
        with self.assertRaises(ValueError):
            poc.prover_generate_certificate(prog, {}, array_len=256)
        five = poc.ProofNode("AXIOM_CONST", "r", poc.Interval(5, 5), (), "pc=0")
        certs = [
            poc.ProofNode("RULE_BOUNDS_OK", "r", poc.Interval(5, 5), (five,), f"pc={pc}:len=256") for pc in (1, 2)
        ]
        ok, _ = poc.trusted_check_certificate(prog, {}, array_len=256, certificates=certs)
        self.assertFalse(ok)

    def test_tcb_rejects_malformed_notes_without_crashing(self) -> None:
        prog = [poc.Instr("CONST", "i", "", 3), poc.Instr("LOAD", "acc", "i", 0)]
        for note in ("", "pc=", "pc=x", "pc=-2", "pc=99"):
            leaf = poc.ProofNode("AXIOM_CONST", "i", poc.Interval(3, 3), (), note)
            cert = poc.ProofNode("RULE_BOUNDS_OK", "i", poc.Interval(3, 3), (leaf,), "pc=1:len=8")
            ok, _ = poc.trusted_check_certificate(prog, {}, array_len=8, certificates=[cert])
            self.assertFalse(ok, note)


if __name__ == "__main__":
    unittest.main()
