"""Unit tests for Year 3-4 Module 02: Computer Architecture."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y34_02_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestYear34Arch(unittest.TestCase):
    def test_forwarding_reduces_cpi(self) -> None:
        prog = [poc.Insn("LOAD", 1, 10, None), poc.Insn("ADD", 2, 1, 3), poc.Insn("ADD", 4, 2, 5)] * 10
        nf = poc.simulate_pipeline_cycles(prog, forwarding=False)
        fw = poc.simulate_pipeline_cycles(prog, forwarding=True)
        self.assertLess(fw["cpi"], nf["cpi"])

    def test_gshare_outperforms_bimodal_on_correlated_trace(self) -> None:
        bp = poc.eval_branch_predictors(poc.generate_correlated_branch_trace(300))
        self.assertGreater(bp["gshare_pct"], bp["bimodal_2bit_pct"])
        self.assertGreater(bp["gshare_pct"], 95.0)

    def test_4way_cache_eliminates_strided_conflict_misses(self) -> None:
        addrs = [arr * 16384 + off for _ in range(20) for off in range(0, 2048, 64) for arr in range(4)]
        c1 = poc.sim_cache(addrs, 16384, 64, ways=1)
        c4 = poc.sim_cache(addrs, 16384, 64, ways=4)
        self.assertLess(c1["hit_rate_pct"], 10.0)
        self.assertGreater(c4["hit_rate_pct"], 90.0)


if __name__ == "__main__":
    unittest.main()
