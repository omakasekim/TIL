"""Unit tests for Graduate Module 03: SSA Construction & Abstract Interpretation."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("g03_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGraduateCompilers(unittest.TestCase):
    def test_ssa_phi_placement_on_loop_diamond(self) -> None:
        preds = {
            "entry": [],
            "loop_hdr": ["entry", "latch"],
            "then": ["loop_hdr"],
            "else": ["loop_hdr"],
            "latch": ["then", "else"],
            "exit": ["loop_hdr"],
        }
        phis = poc.place_phi_nodes("entry", preds, {"x": {"entry", "then", "else"}})
        self.assertEqual(phis["x"], {"latch", "loop_hdr"})

    def test_unreachable_blocks_do_not_change_the_result(self) -> None:
        preds = {
            "entry": [],
            "a": ["entry"],
            "b": ["entry"],
            "join": ["a", "b", "after_return"],
            "after_return": [],
        }
        self.assertEqual(poc.compute_dominators("entry", preds)["join"], {"entry", "join"})
        self.assertEqual(poc.place_phi_nodes("entry", preds, {"x": {"entry", "a"}})["x"], {"join"})
        # Straight-line code joined only by a dead block needs no Phi
        line = {"entry": [], "next": ["entry", "after_return"], "after_return": []}
        self.assertEqual(poc.place_phi_nodes("entry", line, {"x": {"entry"}})["x"], set())

    def test_back_edge_to_entry_needs_a_phi(self) -> None:
        preds = {"entry": ["body"], "body": ["entry"]}
        self.assertEqual(poc.place_phi_nodes("entry", preds, {"x": {"body"}})["x"], {"entry"})

    def test_interval_analysis_detects_underflow(self) -> None:
        ok, iv = poc.analyze_buffer_safety(poc.Interval(48, 48), poc.Interval(64, 64), buf_size=64)
        self.assertFalse(ok)
        self.assertEqual((iv.lo, iv.hi), (-16, -16))

    def test_ir_dce_removes_dead_instructions(self) -> None:
        ops = [
            ("CONST", "a", 2, 0),
            ("CONST", "b", 3, 0),
            ("ADD", "c", "a", "b"),
            ("MUL", "dead", "c", "b"),
            ("ADD", "out", "c", "arg0"),
        ]
        kept, stats = poc.optimize_ir(ops, {"out"})
        self.assertEqual(stats["after"], 1)
        self.assertEqual(kept[0], ("ADD", "out", 5, "arg0"))


if __name__ == "__main__":
    unittest.main()
