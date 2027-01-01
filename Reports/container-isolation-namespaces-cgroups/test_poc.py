"""Unit tests for Year 4 Module 16: Container Isolation."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_16_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestContainerIsolation(unittest.TestCase):
    def test_pid_and_mount_namespace_isolation(self) -> None:
        ns = poc.ContainerNamespace("c1", "/rootfs/c1", "10.0.1.2")
        self.assertEqual(ns.spawn_process(9001), 1)
        self.assertTrue(ns.can_signal(9001))
        self.assertFalse(ns.can_signal(9002))
        self.assertIsNone(ns.resolve_path("../etc/passwd"))
        self.assertEqual(ns.resolve_path("/app/bin/server"), "/rootfs/c1/app/bin/server")

    def test_cgroups_v2_cpu_and_memory_enforcement(self) -> None:
        no_cg = poc.simulate_noisy_neighbor(cgroups_enabled=False)
        with_cg = poc.simulate_noisy_neighbor(cgroups_enabled=True)
        self.assertEqual(no_cg["web_sla_met_pct"], 0.0)
        self.assertEqual(with_cg["web_sla_met_pct"], 100.0)

        cg = poc.CgroupV2("mem", cpu_quota_ms=50, memory_high_mb=100, memory_max_mb=150)
        self.assertEqual(cg.allocate_memory(80), "OK")
        self.assertEqual(cg.allocate_memory(40), "THROTTLED_HIGH")
        self.assertEqual(cg.allocate_memory(40), "OOM_KILLED")

    def test_seccomp_blocks_privileged_syscalls(self) -> None:
        f = poc.SeccompBPFFilter()
        self.assertEqual(f.check("read"), "ALLOW")
        self.assertEqual(f.check("ptrace"), "ERRNO_EPERM")
        self.assertEqual(f.check("mount"), "ERRNO_EPERM")


    def test_cpu_quota_is_shared_by_all_requests_in_one_period(self) -> None:
        cg = poc.CgroupV2("web", cpu_quota_ms=60)
        self.assertEqual(cg.try_consume_cpu(40), (40, False))
        self.assertEqual(cg.try_consume_cpu(40), (20, True))
        self.assertEqual(cg.try_consume_cpu(5), (0, True))
        self.assertEqual(cg.throttled_periods, 1)
        cg.start_period()
        self.assertEqual(cg.try_consume_cpu(40), (40, False))
        self.assertEqual(cg.cpu_used_ms, 100)


if __name__ == "__main__":
    unittest.main()
