"""Unit tests for Master's Year 2: NVMe Zoned Namespaces (ZNS) vs. Conventional FTL."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("zns_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestNVMeZNS(unittest.TestCase):
    def test_zns_enforces_sequential_append_and_reset(self) -> None:
        zns = poc.ZNSDrive(num_zones=2, pages_per_zone=4)
        for i in range(4):
            self.assertEqual(zns.zone_append(0, i), i)
        with self.assertRaises(RuntimeError):
            zns.zone_append(0, 99)
        zns.zone_reset(0)
        self.assertEqual(zns.zone_append(0, 100), 0)
        self.assertEqual(zns.waf, 1.0)

    def test_ftl_waf_grows_with_utilization_while_zns_stays_unity(self) -> None:
        low = poc.run_utilization_experiment(0.50, seed=11)
        high = poc.run_utilization_experiment(0.90, seed=11)
        self.assertEqual(low["zns_waf"], 1.0)
        self.assertEqual(high["zns_waf"], 1.0)
        self.assertGreater(high["ftl_waf"], low["ftl_waf"])
        self.assertGreater(high["ftl_waf"], 2.5)
        self.assertGreater(high["ftl_p99_us"], high["zns_p99_us"])


if __name__ == "__main__":
    unittest.main()
