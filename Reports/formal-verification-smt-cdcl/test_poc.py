"""Unit tests for PhD Module 01: CDCL SAT Solver & RUP Proof Checker."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_01_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPhdCdcl(unittest.TestCase):
    def test_cdcl_proves_php54_unsat_with_valid_rup_certificate(self) -> None:
        nv, cnf = poc.generate_pigeonhole_cnf(5, 4)
        solver = poc.CdclSolver(nv, cnf)
        sat, dec_c, _ = solver.solve()
        self.assertFalse(sat)
        self.assertTrue(poc.verify_rup_proof(cnf, solver.learned_clauses))
        _, dec_d = poc.solve_dpll(nv, cnf)
        self.assertLess(dec_c, dec_d)

    def test_cdcl_solves_satisfiable_formula(self) -> None:
        cnf = [[1, 2], [-1, 3], [-2, -3], [1, -3]]
        solver = poc.CdclSolver(3, cnf)
        sat, _, _ = solver.solve()
        self.assertTrue(sat)
        for cl in cnf:
            self.assertTrue(any((solver.assign[abs(l)] if l > 0 else not solver.assign[abs(l)]) for l in cl))


if __name__ == "__main__":
    unittest.main()
