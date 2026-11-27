"""Unit tests for Verified Compilers (Symbolic Translation Validation)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_tv_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestTranslationValidation(unittest.TestCase):
    def test_sound_optimizations_validated_and_bugs_caught(self) -> None:
        for name, src_ir, outs in poc.build_ir_benchmarks():
            opt_ir = poc.optimize_ir(src_ir, outs)
            self.assertLessEqual(len(opt_ir), len(src_ir))
            self.assertTrue(poc.validate_translation(src_ir, opt_ir, outs), f"Failed on {name}")
            buggy = poc.inject_miscompilation(opt_ir)
            self.assertFalse(poc.validate_translation(src_ir, buggy, outs), f"Missed bug on {name}")


if __name__ == "__main__":
    unittest.main()
