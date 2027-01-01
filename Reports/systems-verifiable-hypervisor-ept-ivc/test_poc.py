"""Unit tests for Verifiable Micro-Hypervisor (EPT Isolation & IVC)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("sys_hypervisor_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestVerifiableHypervisor(unittest.TestCase):
    def test_private_page_isolation_and_zero_on_reclaim(self) -> None:
        hyp = poc.VerifiableHypervisor(num_pages=32)
        hyp.create_vm(1)
        self.assertTrue(hyp.hvc_donate_to_vm(5, 1, guest_gpa=0))
        self.assertFalse(hyp.attempt_host_illegal_map(5))
        self.assertTrue(hyp.vm_write(1, 0, b"CONFIDENTIAL_DATA"))
        self.assertTrue(hyp.hvc_reclaim_to_host(1, 0))
        self.assertEqual(bytes(hyp.pages[5].data), bytes(poc.PAGE_SIZE))

    def test_ivc_shared_page_communication_and_double_donate_denied(self) -> None:
        hyp = poc.VerifiableHypervisor(num_pages=32)
        hyp.create_vm(1)
        hyp.create_vm(2)
        self.assertTrue(hyp.hvc_donate_to_vm(3, 1, guest_gpa=10))
        # Double donation of already-donated page must fail
        self.assertFalse(hyp.hvc_donate_to_vm(3, 2, guest_gpa=20))
        # Explicit IVC share succeeds and passes messages
        self.assertTrue(hyp.hvc_share_ivc(1, 10, 2, 20))
        self.assertTrue(hyp.vm_write(1, 10, b"HELLO_VM2"))
        self.assertEqual(hyp.vm_read(2, 20, 9), b"HELLO_VM2")

    def test_hypercalls_never_replace_a_mapping_or_reach_an_unknown_vm(self) -> None:
        hyp = poc.VerifiableHypervisor(num_pages=8)
        hyp.create_vm(1)
        hyp.create_vm(2)
        self.assertTrue(hyp.hvc_donate_to_vm(0, 1, guest_gpa=0))
        self.assertTrue(hyp.hvc_donate_to_vm(1, 2, guest_gpa=0))
        self.assertTrue(hyp.vm_write(2, 0, b"PEER_DATA"))
        denied = [
            lambda: hyp.hvc_donate_to_vm(2, 1, guest_gpa=0),  # address already in use in VM 1
            lambda: hyp.hvc_donate_to_vm(2, 9, guest_gpa=0),  # no such VM
            lambda: hyp.hvc_share_ivc(1, 0, 2, 0),  # would replace a private page of VM 2
            lambda: hyp.hvc_share_ivc(1, 0, 9, 0),  # no such VM
            lambda: hyp.hvc_share_ivc(1, 0, 1, 5),  # a VM is not its own peer
            lambda: hyp.hvc_share_ivc(1, 0, 0, 20),  # the Host is not a guest VM
        ]
        for count, call in enumerate(denied, start=1):
            self.assertFalse(call())
            self.assertEqual(hyp.denied_attacks, count)
            hyp.verify_invariants()
        self.assertEqual((hyp.pages[0].state, hyp.pages[2].state), ("VM_PRIVATE", "HOST_OWNED"))
        self.assertEqual(hyp.vm_read(2, 0, 9), b"PEER_DATA")

    def test_host_cannot_map_a_shared_page(self) -> None:
        hyp = poc.VerifiableHypervisor(num_pages=8)
        hyp.create_vm(1)
        hyp.create_vm(2)
        self.assertTrue(hyp.hvc_donate_to_vm(3, 1, guest_gpa=1))
        self.assertTrue(hyp.hvc_share_ivc(1, 1, 2, 1))
        self.assertFalse(hyp.attempt_host_illegal_map(3))
        self.assertTrue(hyp.attempt_host_illegal_map(4))


if __name__ == "__main__":
    unittest.main()
