"""Unit tests for Master's Year 2: TEE / SGX Enclave Isolation & Remote Attestation."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("sgx_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSGXEnclave(unittest.TestCase):
    def test_epc_blocks_untrusted_os_read(self) -> None:
        cpu = poc.SGXHardware(b"key")
        cpu.create_enclave([b"secret_page"])
        with self.assertRaises(poc.EnclaveAccessFault):
            cpu.untrusted_os_read(0)

    def test_remote_attestation_accepts_valid_and_rejects_attacks(self) -> None:
        cpu = poc.SGXHardware(b"root-key")
        mr = cpu.create_enclave([b"enclave-v1"])
        ver = poc.RemoteVerifier(mr, b"root-key")
        q = cpu.generate_quote("rd", "n1")
        self.assertTrue(ver.verify(q)[0])
        self.assertFalse(ver.verify(q)[0])  # replay blocked
        cpu.create_enclave([b"enclave-evil"])
        self.assertFalse(ver.verify(cpu.generate_quote("rd", "n2"))[0])  # tampered blocked

    def test_epc_paging_cliff_above_128mb(self) -> None:
        in_epc = poc.simulate_epc_paging(64, epc_capacity_mb=128, seed=3)
        over_epc = poc.simulate_epc_paging(256, epc_capacity_mb=128, seed=3)
        self.assertGreater(over_epc["slowdown_x"], in_epc["slowdown_x"] * 5.0)


if __name__ == "__main__":
    unittest.main()
