"""Unit tests for PhD-Y2: seL4-Style Capability Microkernel & Fastpath IPC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("sys_sel4_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSeL4Capabilities(unittest.TestCase):
    def test_monotone_rights_attenuation_and_rebadge_prevention(self) -> None:
        k = poc.SeL4Kernel()
        k.create_cnode("srv")
        k.create_cnode("cli")
        k.create_cnode("sub")
        k.create_root_cap("srv", 0, "ep1", rights=poc.Rights.ALL)
        c1 = k.mint("srv", 0, "cli", 0, poc.Rights.WRITE, badge=7)
        self.assertEqual(c1.rights, poc.Rights.WRITE)
        self.assertEqual(c1.badge, 7)

        # Attempting to amplify rights to ALL still yields only WRITE
        c2 = k.mint("cli", 0, "sub", 0, poc.Rights.ALL)
        self.assertEqual(c2.rights, poc.Rights.WRITE)
        self.assertEqual(c2.badge, 7)

        # Attempting to forge a different badge must fail
        with self.assertRaises(poc.CapSecurityError):
            k.mint("cli", 0, "sub", 1, poc.Rights.WRITE, badge=99)

    def test_transitive_cdt_revocation_blocks_ipc(self) -> None:
        k = poc.SeL4Kernel()
        for name in ("srv", "mid", "leaf"):
            k.create_cnode(name)
        k.create_root_cap("srv", 0, "ep1", rights=poc.Rights.ALL)
        k.mint("srv", 0, "mid", 0, poc.Rights.WRITE, badge=11)
        k.mint("mid", 0, "leaf", 0, poc.Rights.WRITE)

        badge, reply, _ = k.ipc_call("leaf", 0, "srv", 0, (1, 2))
        self.assertEqual(badge, 11)
        self.assertEqual(reply, (1 ^ 11, 2 ^ 11))

        # Revoking from srv invalidates both mid and leaf transitively
        revoked = k.revoke("srv", 0)
        self.assertEqual(revoked, 2)
        with self.assertRaises(poc.CapSecurityError):
            k.ipc_call("leaf", 0, "srv", 0, (1, 2))

    def test_mint_cannot_overwrite_a_live_capability(self) -> None:
        k = poc.SeL4Kernel()
        for name in ("srv", "mid", "leaf"):
            k.create_cnode(name)
        k.create_root_cap("srv", 0, "ep1")
        k.mint("srv", 0, "mid", 0, poc.Rights.WRITE)
        k.mint("mid", 0, "leaf", 0, poc.Rights.WRITE)
        with self.assertRaises(poc.CapSecurityError):
            k.mint("srv", 0, "mid", 0, poc.Rights.WRITE)
        with self.assertRaises(poc.CapSecurityError):
            k.create_root_cap("mid", 0, "ep2")
        # The leaf is still reachable from mid, so revoking at mid removes its access
        self.assertEqual(k.revoke("mid", 0), 1)
        with self.assertRaises(poc.CapSecurityError):
            k.ipc_call("leaf", 0, "srv", 0, (1,))


if __name__ == "__main__":
    unittest.main()
