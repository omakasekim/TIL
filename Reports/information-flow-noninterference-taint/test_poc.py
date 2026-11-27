"""Unit tests for Information Flow Control (Volpano-Smith & Noninterference)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_ifc_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestInformationFlow(unittest.TestCase):
    def test_volpano_smith_is_sound_zero_false_negatives(self) -> None:
        for name, prog, labels in poc.build_benchmark_suite():
            if poc.check_volpano_smith(prog, labels, track_pc=True):
                self.assertTrue(
                    poc.is_semantically_noninterfering(prog, labels),
                    f"VSI unsoundly accepted leaky program: {name}",
                )

    def test_explicit_taint_misses_implicit_branch_leak(self) -> None:
        suite = dict((name, (prog, labels)) for name, prog, labels in poc.build_benchmark_suite())
        prog, labels = suite["implicit_branch"]
        self.assertFalse(poc.is_semantically_noninterfering(prog, labels))
        self.assertTrue(poc.check_volpano_smith(prog, labels, track_pc=False))
        self.assertFalse(poc.check_volpano_smith(prog, labels, track_pc=True))


if __name__ == "__main__":
    unittest.main()
