"""Unit tests for 3D Ray-Sphere Intersection and BVH Acceleration."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("gfx_bvh_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRaytracingBVH(unittest.TestCase):
    def test_bvh_matches_brute_force_exactly(self) -> None:
        scene = poc.make_scene(100, seed=9)
        bvh = poc.build_bvh(scene, leaf_size=2)
        rays = poc.generate_camera_rays(12, 8)
        total_brute = 0
        total_bvh = 0
        for orig, d in rays:
            s1, t1, c1 = poc.trace_brute(scene, orig, d)
            s2, t2, c2 = poc.trace_bvh(bvh, orig, d)
            self.assertEqual(s1, s2)
            self.assertAlmostEqual(t1, t2, places=6)
            total_brute += c1
            total_bvh += c2
        self.assertLess(total_bvh, total_brute / 4)


if __name__ == "__main__":
    unittest.main()
