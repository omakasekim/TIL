"""Unit tests for Filesystem Internals: Inodes & WAL Journaling."""

from __future__ import annotations

import importlib.util
import random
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

    def test_replacing_a_file_frees_the_old_inode_and_blocks(self) -> None:
        for journaling in (True, False):
            fs = poc.InodeFS(num_blocks=64, journaling=journaling)
            for size in (900, 30, 400):
                fs.write_file("a", b"z" * size)
                self.assertEqual(fs.read_file("a"), b"z" * size)
                self.assertEqual(fs.fsck(), {"orphan_inodes": 0, "leaked_blocks": 0})

    def test_committed_overwrite_survives_a_crash(self) -> None:
        fs = poc.InodeFS(num_blocks=64, journaling=True)
        fs.write_file("a", b"old")
        fs.write_file("a", b"lost", crash_step=1)
        self.assertEqual(fs.recover_wal(), (0, 1))
        self.assertEqual(fs.read_file("a"), b"old")
        fs.write_file("a", b"new", crash_step=2)
        self.assertEqual(fs.recover_wal(), (1, 0))
        self.assertEqual(fs.read_file("a"), b"new")
        self.assertEqual(fs.fsck(), {"orphan_inodes": 0, "leaked_blocks": 0})

    def test_two_committed_entries_do_not_share_blocks(self) -> None:
        fs = poc.InodeFS(num_blocks=64, journaling=True)
        fs.write_file("a", b"AAAA", crash_step=2)
        fs.write_file("b", b"BBBB", crash_step=2)
        self.assertEqual(fs.recover_wal(), (2, 0))
        self.assertEqual((fs.read_file("a"), fs.read_file("b")), (b"AAAA", b"BBBB"))

    def test_indirect_block_holds_the_pointers_and_limits_file_size(self) -> None:
        for journaling in (True, False):
            fs = poc.InodeFS(num_blocks=64, journaling=journaling)
            payload = bytes(i % 251 for i in range(20 * 64))
            fs.write_file("max", payload)
            self.assertEqual(fs.read_file("max"), payload)
            inode = fs.inodes[fs.directory["max"]]
            raw = fs.blocks[inode.indirect_block]
            self.assertEqual([int.from_bytes(raw[i : i + 4], "little") for i in range(0, 64, 4)], inode.indirect_ptrs)
            with self.assertRaises(ValueError):
                fs.write_file("big", payload + b"x")
            self.assertEqual(fs.fsck(), {"orphan_inodes": 0, "leaked_blocks": 0})

    def test_random_crashes_match_a_plain_dictionary(self) -> None:
        for seed in range(30):
            rng = random.Random(seed)
            fs = poc.InodeFS(num_blocks=128, journaling=True)
            expected = {}
            for step in range(40):
                name = f"f{rng.randrange(4)}"
                payload = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 1281)))
                crash = rng.choice([None, None, 1, 2])
                fs.write_file(name, payload, crash_step=crash)
                if crash != 1:
                    expected[name] = payload
                if crash is not None:
                    fs.recover_wal()
                self.assertEqual({n: fs.read_file(n) for n in fs.directory}, expected)
                self.assertEqual(fs.fsck(), {"orphan_inodes": 0, "leaked_blocks": 0})


if __name__ == "__main__":
    unittest.main()
