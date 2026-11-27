#!/usr/bin/env python3
"""Computer Graphics: 3D Ray-Sphere Intersection & Bounding Volume Hierarchy (BVH).

Implements:
1. 3D Vector math, Ray-Sphere quadratic intersection, and Kay-Kajiya Slab Ray-AABB intersection.
2. Recursive Bounding Volume Hierarchy (BVH) acceleration tree using longest-axis median split.
3. Exact hit-distance equivalence verification and benchmark comparing O(N) Brute-Force vs.
   O(log N) BVH ray-intersection tests and render latency across scene complexities.
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

Vec3 = Tuple[float, float, float]


def v_sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_norm(a: Vec3) -> Vec3:
    inv = 1.0 / math.sqrt(v_dot(a, a))
    return (a[0] * inv, a[1] * inv, a[2] * inv)


@dataclass(frozen=True)
class Sphere:
    sid: int
    center: Vec3
    radius: float

    def bounds(self) -> Tuple[Vec3, Vec3]:
        cx, cy, cz = self.center
        r = self.radius
        return (cx - r, cy - r, cz - r), (cx + r, cy + r, cz + r)

    def intersect(self, orig: Vec3, direction: Vec3, t_max: float) -> Optional[float]:
        oc = v_sub(orig, self.center)
        b = v_dot(oc, direction)
        c = v_dot(oc, oc) - self.radius * self.radius
        disc = b * b - c
        if disc < 0.0:
            return None
        sq = math.sqrt(disc)
        t = -b - sq
        if 1e-4 < t < t_max:
            return t
        t = -b + sq
        if 1e-4 < t < t_max:
            return t
        return None


def aabb_hit(bmin: Vec3, bmax: Vec3, orig: Vec3, inv_dir: Vec3, t_max: float) -> bool:
    tmin = 1e-4
    tmax = t_max
    for axis in range(3):
        t0 = (bmin[axis] - orig[axis]) * inv_dir[axis]
        t1 = (bmax[axis] - orig[axis]) * inv_dir[axis]
        if t0 > t1:
            t0, t1 = t1, t0
        if t0 > tmin:
            tmin = t0
        if t1 < tmax:
            tmax = t1
        if tmax < tmin:
            return False
    return True


@dataclass
class BvhNode:
    bmin: Vec3
    bmax: Vec3
    left: Optional[BvhNode] = None
    right: Optional[BvhNode] = None
    spheres: Optional[List[Sphere]] = None


def build_bvh(spheres: List[Sphere], leaf_size: int = 2) -> BvhNode:
    bmin = (
        min(s.center[0] - s.radius for s in spheres),
        min(s.center[1] - s.radius for s in spheres),
        min(s.center[2] - s.radius for s in spheres),
    )
    bmax = (
        max(s.center[0] + s.radius for s in spheres),
        max(s.center[1] + s.radius for s in spheres),
        max(s.center[2] + s.radius for s in spheres),
    )
    if len(spheres) <= leaf_size:
        return BvhNode(bmin=bmin, bmax=bmax, spheres=list(spheres))
    extents = (bmax[0] - bmin[0], bmax[1] - bmin[1], bmax[2] - bmin[2])
    axis = 0 if extents[0] >= extents[1] and extents[0] >= extents[2] else (1 if extents[1] >= extents[2] else 2)
    ordered = sorted(spheres, key=lambda s: s.center[axis])
    mid = len(ordered) // 2
    return BvhNode(
        bmin=bmin,
        bmax=bmax,
        left=build_bvh(ordered[:mid], leaf_size),
        right=build_bvh(ordered[mid:], leaf_size),
    )


def trace_brute(spheres: List[Sphere], orig: Vec3, direction: Vec3) -> Tuple[Optional[int], float, int]:
    best_t = 1e9
    best_id: Optional[int] = None
    tests = 0
    for s in spheres:
        tests += 1
        t = s.intersect(orig, direction, best_t)
        if t is not None:
            best_t = t
            best_id = s.sid
    return best_id, best_t, tests


def trace_bvh(root: BvhNode, orig: Vec3, direction: Vec3) -> Tuple[Optional[int], float, int]:
    inv_dir = (
        1.0 / direction[0] if abs(direction[0]) > 1e-12 else 1e12,
        1.0 / direction[1] if abs(direction[1]) > 1e-12 else 1e12,
        1.0 / direction[2] if abs(direction[2]) > 1e-12 else 1e12,
    )
    best_t = 1e9
    best_id: Optional[int] = None
    tests = 0
    stack: List[BvhNode] = [root]
    while stack:
        node = stack.pop()
        if not aabb_hit(node.bmin, node.bmax, orig, inv_dir, best_t):
            continue
        if node.spheres is not None:
            for s in node.spheres:
                tests += 1
                t = s.intersect(orig, direction, best_t)
                if t is not None:
                    best_t = t
                    best_id = s.sid
        else:
            if node.left is not None:
                stack.append(node.left)
            if node.right is not None:
                stack.append(node.right)
    return best_id, best_t, tests


def make_scene(n_spheres: int, seed: int = 42) -> List[Sphere]:
    rng = random.Random(seed)
    return [
        Sphere(
            sid=i,
            center=(rng.uniform(-12.0, 12.0), rng.uniform(-8.0, 8.0), rng.uniform(5.0, 35.0)),
            radius=rng.uniform(0.35, 0.9),
        )
        for i in range(n_spheres)
    ]


def generate_camera_rays(w: int = 24, h: int = 16) -> List[Tuple[Vec3, Vec3]]:
    orig = (0.0, 0.0, -5.0)
    rays: List[Tuple[Vec3, Vec3]] = []
    for y in range(h):
        ny = (1.0 - 2.0 * (y + 0.5) / h) * 0.55
        for x in range(w):
            nx = (2.0 * (x + 0.5) / w - 1.0) * 0.85
            rays.append((orig, v_norm((nx, ny, 1.0))))
    return rays


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    rays = generate_camera_rays(24, 16)  # 384 primary rays
    counts = [30, 80, 160, 300]
    brute_ms: List[float] = []
    bvh_ms: List[float] = []
    brute_tests: List[int] = []
    bvh_tests: List[int] = []

    for n in counts:
        scene = make_scene(n, seed=42 + n)
        bvh = build_bvh(scene, leaf_size=2)

        t0 = time.perf_counter()
        bt = 0
        hits_brute = []
        for orig, d in rays:
            sid, dist, cnt = trace_brute(scene, orig, d)
            bt += cnt
            hits_brute.append((sid, round(dist, 6)))
        brute_ms.append(round((time.perf_counter() - t0) * 1000.0, 3))
        brute_tests.append(bt)

        t1 = time.perf_counter()
        vt = 0
        hits_bvh = []
        for orig, d in rays:
            sid, dist, cnt = trace_bvh(bvh, orig, d)
            vt += cnt
            hits_bvh.append((sid, round(dist, 6)))
        bvh_ms.append(round((time.perf_counter() - t1) * 1000.0, 3))
        bvh_tests.append(vt)
        assert hits_brute == hits_bvh

    reduction = round(brute_tests[-1] / max(bvh_tests[-1], 1), 2)

    line_chart(
        title="Raytracing Render Time: Brute-Force O(N) vs. BVH O(log N) (384 Rays)",
        subtitle="BVH spatial culling keeps raytracing time nearly flat as scene sphere count scales 10x",
        x_labels=[f"{n} spheres" for n in counts],
        series=[("Brute-Force (ms)", brute_ms), ("BVH Accelerated (ms)", bvh_ms)],
        y_label="Render Time (ms)",
        out_path=out_dir / "raytrace_bvh_scaling.svg",
    )

    bar_chart(
        title="Ray-Sphere Intersection Tests on 300-Sphere Scene (384 Primary Rays)",
        subtitle=f"BVH reduces primitive intersection tests by {reduction}x with identical pixel hits",
        labels=["Brute-Force Scan", "BVH Tree Traversal"],
        values=[float(brute_tests[-1]), float(bvh_tests[-1])],
        y_label="Ray-Sphere Tests",
        out_path=out_dir / "bvh_intersection_reduction.svg",
        colors=["#f43f5e", "#34d399"],
    )

    return {
        "sphere_counts": counts,
        "brute_ms": brute_ms,
        "bvh_ms": bvh_ms,
        "brute_tests_300": brute_tests[-1],
        "bvh_tests_300": bvh_tests[-1],
        "test_reduction_factor": reduction,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
