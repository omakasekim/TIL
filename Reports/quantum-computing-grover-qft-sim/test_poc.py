"""Unit tests for Quantum Computing Simulator (Grover's Search & QFT)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_qsim_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestQuantumSimulator(unittest.TestCase):
    def test_grover_amplifies_target_above_95_pct_on_6_qubits(self) -> None:
        _, trace = poc.grover_search(6, target=19, iterations=6)
        self.assertGreater(trace[-1], 0.95)
        self.assertLess(trace[0], 0.02)

    def test_qft_exact_roundtrip_and_period_peaks(self) -> None:
        res = poc.qft_period_finding_demo(n_qubits=5, period=4)
        self.assertAlmostEqual(res["roundtrip_fidelity"], 1.0, places=8)
        self.assertEqual(set(res["frequency_peaks"].keys()), {0, 8, 16, 24})


if __name__ == "__main__":
    unittest.main()
