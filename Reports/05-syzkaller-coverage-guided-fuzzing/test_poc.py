"""Unit tests for syzkaller Coverage-Guided Kernel Fuzzing PoC."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("r05_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSyzkallerPoC(unittest.TestCase):
    def test_exact_sequence_triggers_kasan_underflow(self) -> None:
        inode = poc.MiniExt4Inode()
        seq = [
            poc.SyscallOp("create"),
            poc.SyscallOp("write_inline", 32, 0),
            poc.SyscallOp("setxattr"),
            poc.SyscallOp("corrupt_ibody", 7, 0),
            poc.SyscallOp("fallocate", 0, 0x240FAA3),
        ]
        with self.assertRaises(poc.KasanViolation) as ctx:
            for op in seq:
                inode.execute(op)
        self.assertEqual(ctx.exception.func, "ext4_xattr_set_entry")
        self.assertEqual(ctx.exception.size, -16)

    def test_coverage_guided_finds_crash_and_emits_c_reproducer(self) -> None:
        res = poc.run_fuzzer(guided=True, budget=2000, seed=12)
        self.assertTrue(res["crash_found"])
        self.assertIn("fallocate(fd, 0, 7,", res["c_reproducer"])
        self.assertGreaterEqual(res["edges_covered"], 10)

    def test_c_reproducer_declares_everything_it_uses(self) -> None:
        prog = [
            poc.SyscallOp("create"),
            poc.SyscallOp("write_inline", 16),
            poc.SyscallOp("write_inline", 128),
            poc.SyscallOp("setxattr"),
            poc.SyscallOp("fallocate", 0, 64),
        ]
        src = poc.syz_prog2c(prog)
        self.assertIn("char buf[128];", src)
        self.assertIn("#include <sys/xattr.h>", src)
        self.assertTrue(src.startswith("#define _GNU_SOURCE"))
        cc = shutil.which("cc")
        if cc and sys.platform == "linux":
            done = subprocess.run(
                [cc, "-Werror=implicit-function-declaration", "-fsyntax-only", "-x", "c", "-"],
                input=src, capture_output=True, text=True, check=False,
            )
            self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
