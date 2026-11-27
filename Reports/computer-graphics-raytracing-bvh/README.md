# Computer Graphics: 3D Ray-Sphere Intersection & Bounding Volume Hierarchy (BVH)

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Raytracing renders physically accurate visibility by casting primary and secondary rays against 3D scene geometry. Naive brute-force intersection scales linearly $O(N)$ per ray, making large scenes intractable. This module implements 3D Ray-Sphere quadratic intersection, Kay-Kajiya Slab Ray-AABB intersection, and a recursive longest-axis median-split Bounding Volume Hierarchy (BVH) acceleration tree, verifying pixel-exact hit equivalence while measuring intersection-test reduction and render-time scaling.

## Architecture

```mermaid
flowchart LR
    Cam["Camera (384 Primary Rays)"] --> Mode{"Acceleration"}
    Mode -->|"O(N) Scan"| Brute["Test Every Sphere in Scene"]
    Mode -->|"O(log N) BVH"| Tree["Traverse BVH via Slab Ray-AABB Test"]
    Tree -->|"AABB Hit"| Leaf["Test Leaf Spheres (leaf_size=2)"]
    Tree -->|"AABB Miss"| Cull["Cull Entire Subtree"]
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### 384 Primary Rays Across Increasing Scene Complexity (Exact Hit Equivalence Verified)

| Scene Spheres ($N$) | Brute-Force Time (ms) | BVH Time (ms) | Render Speedup |
|---:|---:|---:|---:|
| 30 | 2.521 | 1.066 | 2.4x |
| 80 | 7.529 | 1.819 | 4.1x |
| 160 | 13.012 | 2.532 | 5.1x |
| 300 | 25.889 | 3.391 | 7.6x |

### Primitive Intersection Tests on 300-Sphere Scene

| Traversal Method | Ray-Sphere Tests | Reduction Factor |
|---|---:|---:|
| Brute-Force Scan | 115,200 | 1.0x |
| BVH Tree Traversal | 1,495 | 77.1x |

## Visualizations

![Raytracing Render Time: Brute-Force vs. BVH](charts/raytrace_bvh_scaling.svg)

![Ray-Sphere Intersection Tests on 300-Sphere Scene](charts/bvh_intersection_reduction.svg)

## Key Takeaways

- **BVH Spatial Culling** eliminates `98.7%` of primitive tests on a 300-sphere scene (`115,200 -> 1,495` tests, a `77.1x` reduction) with identical nearest-hit distances for every ray.
- As scene complexity grows `10x` (`30 -> 300` spheres), brute-force time grows `10.3x` (`2.52 -> 25.89 ms`) while BVH traversal grows only `3.2x` (`1.07 -> 3.39 ms`).

## Verification

```bash
python3 Reports/computer-graphics-raytracing-bvh/poc.py
python3 -m unittest discover -s Reports/computer-graphics-raytracing-bvh -p "test_*.py"
```
