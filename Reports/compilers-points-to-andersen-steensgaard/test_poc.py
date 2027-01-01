"""Unit tests for Masters-Y1 Module 10: Andersen vs. Steensgaard Points-To Analysis."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m10_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPointsToAnalysis(unittest.TestCase):
    def test_andersen_directional_precision_beats_steensgaard(self) -> None:
        # a = &o1; b = &o2; c = a; c = b;
        # Andersen: pts(a)={o1}, pts(b)={o2}, pts(c)={o1, o2}
        # Steensgaard: merges targets of a, b, c -> all point to {o1, o2}
        stmts = [
            poc.Stmt("ALLOC", "a", "o1"),
            poc.Stmt("ALLOC", "b", "o2"),
            poc.Stmt("COPY", "c", "a"),
            poc.Stmt("COPY", "c", "b"),
        ]
        a_pts, _ = poc.solve_andersen(stmts)
        s_pts, _ = poc.SteensgaardSolver().solve(stmts)

        self.assertEqual(a_pts["a"], {"o1"})
        self.assertEqual(a_pts["b"], {"o2"})
        self.assertEqual(a_pts["c"], {"o1", "o2"})
        self.assertEqual(s_pts["a"], {"o1", "o2"})
        self.assertEqual(s_pts["b"], {"o1", "o2"})

    def test_indirect_store_and_load_soundness(self) -> None:
        # p = &x; q = &o1; *p = q; r = *p;  =>  o1 in pts(r)
        stmts = [
            poc.Stmt("ALLOC", "p", "x"),
            poc.Stmt("ALLOC", "q", "o1"),
            poc.Stmt("STORE", "p", "q"),
            poc.Stmt("LOAD", "r", "p"),
        ]
        a_pts, _ = poc.solve_andersen(stmts)
        s_pts, _ = poc.SteensgaardSolver().solve(stmts)
        self.assertIn("o1", a_pts["r"])
        self.assertIn("o1", s_pts["r"])

    def test_steensgaard_is_sound_superset_of_andersen(self) -> None:
        prog = poc.generate_pointer_program(40, seed=7)
        a_pts, _ = poc.solve_andersen(prog)
        s_pts, _ = poc.SteensgaardSolver().solve(prog)
        for v in s_pts:
            if v.startswith("v"):
                self.assertTrue(a_pts[v].issubset(s_pts[v]))

    def test_operation_count_does_not_depend_on_string_hashing(self) -> None:
        code = (
            "import runpy, sys; m = runpy.run_path(sys.argv[1]); "
            "print(m['solve_andersen'](m['generate_pointer_program'](120, seed=220))[1])"
        )
        counts = {
            subprocess.run(
                [sys.executable, "-c", code, str(Path(__file__).parent / "poc.py")],
                env={**os.environ, "PYTHONHASHSEED": str(seed)}, capture_output=True, text=True, check=True,
            ).stdout.strip()
            for seed in range(4)
        }
        self.assertEqual(counts, {"2241"})


if __name__ == "__main__":
    unittest.main()
