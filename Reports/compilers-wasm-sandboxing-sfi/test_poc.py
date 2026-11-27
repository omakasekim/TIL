"""Unit tests for Master's Year 2: WebAssembly Sandboxing & SFI."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("wasm_sfi_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestWasmSFI(unittest.TestCase):
    def test_valid_store_load_roundtrip_all_modes(self) -> None:
        prog = [("CONST", 128), ("CONST", 0xDEADBEEF), ("STORE32", 0), ("CONST", 128), ("LOAD32", 0)]
        for mode in ("bounds_check", "bitmask", "guard_page"):
            vm = poc.WasmSFIVM(mem_size=65536, mode=mode)
            self.assertEqual(vm.execute(prog), 0xDEADBEEF)

    def test_oob_access_trapped_in_bounds_check_and_guard_page(self) -> None:
        for mode in ("bounds_check", "guard_page"):
            vm = poc.WasmSFIVM(mem_size=65536, mode=mode)
            with self.assertRaises(poc.SandboxTrap):
                vm.execute([("CONST", 65536), ("LOAD32", 0)])
            self.assertEqual(vm.stats.traps_caught, 1)

    def test_overhead_ordering_guard_lt_bitmask_lt_bounds(self) -> None:
        prog = poc.build_workload(500, mem_ratio=0.5, seed=1)
        vms = {m: poc.WasmSFIVM(65536, m) for m in ("bounds_check", "bitmask", "guard_page")}
        for vm in vms.values():
            vm.execute(prog)
        self.assertEqual(vms["guard_page"].stats.sfi_extra_instructions, 0)
        self.assertLess(vms["bitmask"].stats.sfi_extra_instructions, vms["bounds_check"].stats.sfi_extra_instructions)


if __name__ == "__main__":
    unittest.main()
