"""Unit tests for Filesystem Internals: Inodes & WAL Journaling."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("fs_inode_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestInodeJournaling(unittest.TestCase):
    def test_direct_and_indirect_roundtrip(self) -> None:
        fs = poc.InodeFS(num_blocks=64, journaling=True)
        payload = bytes(range(256)) + b"extra-indirect-payload" * 8
        fs.write_file("big.dat", payload)
        self.assertEqual(fs.read_file("big.dat"), payload)
        inode = fs.inodes[fs.directory["big.dat"]]
        self.assertEqual(len(inode.direct), 4)
        self.assertIsNotNone(inode.indirect_block)
        self.assertGreater(len(inode.indirect_ptrs), 0)

    def test_wal_recovers_committed_and_discards_uncommitted(self) -> None:
        fs = poc.InodeFS(num_blocks=64, journaling=True)
        fs.write_file("uncommitted.txt", b"should-vanish", crash_step=1)
        fs.write_file("committed.txt", b"must-survive", crash_step=2)
        replayed, discarded = fs.recover_wal()
        self.assertEqual(replayed, 1)
        self.assertEqual(discarded, 1)
        self.assertNotIn("uncommitted.txt", fs.directory)
        self.assertEqual(fs.read_file("committed.txt"), b"must-survive")
        self.assertEqual(fs.fsck(), {"orphan_inodes": 0, "leaked_blocks": 0})

    def test_unjournaled_crash_causes_inconsistency(self) -> None:
        fs = poc.InodeFS(num_blocks=64, journaling=False)
        fs.write_file("a.txt", b"leak" * 40, crash_step=1)
        fs.write_file("b.txt", b"orphan" * 10, crash_step=2)
        audit = fs.fsck()
        self.assertGreater(audit["leaked_blocks"], 0)
        self.assertEqual(audit["orphan_inodes"], 1)


if __name__ == "__main__":
    unittest.main()
