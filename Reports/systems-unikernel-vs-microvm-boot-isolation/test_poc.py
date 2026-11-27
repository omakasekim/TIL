"""Unit tests for Unikernel vs. MicroVM vs. Container Boot & Isolation PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_unikernel_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestUnikernelMicroVM(unittest.TestCase):
    def test_unikernel_beats_microvm_and_vm_in_boot_density_and_isolation(self) -> None:
        res = poc.run_benchmarks()
        by_name = {r["runtime"]: r for r in res["runtime_rows"]}
        uni = by_name["Unikernel (LibOS)"]
        mvm = by_name["MicroVM (Firecracker)"]
        ctr = by_name["Container (runc)"]
        vm = by_name["Traditional VM"]

        self.assertLess(uni["p50_boot_ms"], ctr["p50_boot_ms"])
        self.assertLess(ctr["p50_boot_ms"], mvm["p50_boot_ms"])
        self.assertLess(mvm["p50_boot_ms"], vm["p50_boot_ms"])
        self.assertGreater(uni["max_instances_16gb"], mvm["max_instances_16gb"])
        self.assertGreater(uni["isolation_score"], ctr["isolation_score"])


if __name__ == "__main__":
    unittest.main()
