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

    def test_quote_fields_cannot_be_shifted_to_get_a_fresh_nonce(self) -> None:
        cpu = poc.SGXHardware(b"root-key")
        mr = cpu.create_enclave([b"enclave-v1"])
        ver = poc.RemoteVerifier(mr, b"root-key")
        quote = cpu.generate_quote("pubkey|extra", "n1")
        self.assertTrue(ver.verify(quote)[0])
        shifted = poc.AttestationQuote(mr, "pubkey", "extra|n1", quote.signature)
        self.assertEqual(ver.verify(shifted), (False, "INVALID_SIGNATURE_REJECTED"))

    def test_measurement_covers_page_boundaries(self) -> None:
        cpu = poc.SGXHardware(b"root-key")
        two_pages = cpu.create_enclave([b"code", b"data"])
        one_page = cpu.create_enclave([b"code" + b"EEXTEND" + (1).to_bytes(4, "little") + b"data"])
        self.assertNotEqual(two_pages, one_page)

    def test_paging_rate_matches_the_share_of_pages_outside_the_epc(self) -> None:
        for ws in (32, 128):
            res = poc.simulate_epc_paging(ws, epc_capacity_mb=128)
            self.assertEqual((res["epc_swaps"], res["slowdown_x"]), (0.0, 1.0))
        for ws in (192, 384):
            res = poc.simulate_epc_paging(ws, epc_capacity_mb=128)
            self.assertAlmostEqual(res["epc_swaps"] / 4000, 1 - 128 / ws, delta=0.03)


if __name__ == "__main__":
    unittest.main()
