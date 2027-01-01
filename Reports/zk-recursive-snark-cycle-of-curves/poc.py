#!/usr/bin/env python3
"""Recursive SNARKs & Cycle of Elliptic Curves (Pasta-Style 2-Cycle) Simulator.

Implements:
1. Real small prime-order 2-cycle of elliptic curves (E_1 / F_p, E_2 / F_q)
   where |E_1(F_p)| = q and |E_2(F_q)| = p (both prime), with full affine point
   addition, doubling, and scalar multiplication.
2. The accumulation loop of Incrementally Verifiable Computation (IVC), alternating
   between E_1 (whose scalar field is F_q, native to E_2's base field) and E_2
   (whose scalar field is F_p, native to E_1's base field). The verifier circuits
   that would prove each step are not built.
3. Constraint-count estimate comparing Native Cycle-of-Curves recursion vs.
   Single-Curve Non-Native Field Arithmetic (limb-decomposed bigint emulation
   with carry propagation and range checks).
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

Point = Optional[Tuple[int, int]]  # None = point at infinity


@dataclass(frozen=True)
class EllipticCurve:
    """Short Weierstrass curve y^2 = x^3 + a*x + b over F_p of prime order n."""

    name: str
    p: int
    a: int
    b: int
    order: int
    generator: Tuple[int, int]

    def is_on_curve(self, pt: Point) -> bool:
        if pt is None:
            return True
        x, y = pt
        return (y * y - (x * x * x + self.a * x + self.b)) % self.p == 0

    def add(self, p1: Point, p2: Point) -> Point:
        if p1 is None:
            return p2
        if p2 is None:
            return p1
        x1, y1 = p1
        x2, y2 = p2
        if x1 == x2 and (y1 + y2) % self.p == 0:
            return None
        if p1 == p2:
            num = (3 * x1 * x1 + self.a) % self.p
            den = pow((2 * y1) % self.p, self.p - 2, self.p)
        else:
            num = (y2 - y1) % self.p
            den = pow((x2 - x1) % self.p, self.p - 2, self.p)
        lam = (num * den) % self.p
        x3 = (lam * lam - x1 - x2) % self.p
        y3 = (lam * (x1 - x3) - y1) % self.p
        return (x3, y3)

    def mul(self, k: int, pt: Point) -> Point:
        k = k % self.order
        res: Point = None
        addend = pt
        while k > 0:
            if k & 1:
                res = self.add(res, addend)
            addend = self.add(addend, addend)
            k >>= 1
        return res


def _is_prime(n: int) -> bool:
    if n < 2:
        return False
    for d in range(2, int(n**0.5) + 1):
        if n % d == 0:
            return False
    return True


def _count_curve_points(p: int, a: int, b: int) -> Tuple[int, Optional[Tuple[int, int]]]:
    """Exact point count |E(F_p)| via Legendre symbol + first affine point."""
    count = 1  # point at infinity
    first_pt: Optional[Tuple[int, int]] = None
    for x in range(p):
        rhs = (x * x * x + a * x + b) % p
        if rhs == 0:
            count += 1
            if first_pt is None:
                first_pt = (x, 0)
        else:
            leg = pow(rhs, (p - 1) // 2, p)
            if leg == 1:
                count += 2
                if first_pt is None:
                    # Find square root (p % 4 == 3 or simple scan for small p)
                    for y in range(1, p):
                        if (y * y) % p == rhs:
                            first_pt = (x, y)
                            break
    return count, first_pt


def find_curve_2cycle(start_p: int = 191) -> Tuple[EllipticCurve, EllipticCurve]:
    """Search for a genuine Pasta-style 2-cycle: y^2 = x^3 + b1 over F_p and y^2 = x^3 + b2 over F_q
    such that |E1(F_p)| = q and |E2(F_q)| = p with both p and q prime (p != q).
    """
    for p in range(start_p, start_p + 200):
        if not _is_prime(p):
            continue
        for b1 in range(1, 20):
            q, g1 = _count_curve_points(p, 0, b1)
            if q == p or not _is_prime(q) or g1 is None:
                continue
            for b2 in range(1, 20):
                n2, g2 = _count_curve_points(q, 0, b2)
                if n2 == p and g2 is not None:
                    e1 = EllipticCurve("MiniPallas", p, 0, b1, q, g1)
                    e2 = EllipticCurve("MiniVesta", q, 0, b2, p, g2)
                    # Verify generator orders
                    assert e1.mul(q, g1) is None and e1.mul(1, g1) is not None
                    assert e2.mul(p, g2) is None and e2.mul(1, g2) is not None
                    return e1, e2
    raise RuntimeError("No 2-cycle found in search range")


@dataclass
class IVCAccumulator:
    step: int
    state_z: int
    comm_e1: Point  # commitment on E_1 (coordinates in F_p -> verified in E_2 circuit)
    comm_e2: Point  # commitment on E_2 (coordinates in F_q -> verified in E_1 circuit)
    scalar_e1: int  # running scalar in F_q
    scalar_e2: int  # running scalar in F_p


def _challenge(tag: str, step: int, acc: Point, step_comm: Point, order: int) -> int:
    """Nonzero folding challenge bound to the accumulator and the new commitment."""
    digest = hashlib.sha256(f"{tag}:{step}:{acc}:{step_comm}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % (order - 1) + 1


def _coordinates(pt: Point) -> Tuple[int, int]:
    """Affine coordinates; infinity becomes (0, 0), which is on neither curve."""
    return pt if pt is not None else (0, 0)


def decide(e1: EllipticCurve, e2: EllipticCurve, acc: IVCAccumulator) -> bool:
    """Final decider: open both accumulators with one scalar multiplication each.

    This covers the commitments only. That every state follows from the previous one would
    have to be proved by the verifier circuits, which this simulator does not build.
    """
    ok_e1 = e1.mul(acc.scalar_e1, e1.generator) == acc.comm_e1
    ok_e2 = e2.mul(acc.scalar_e2, e2.generator) == acc.comm_e2
    return ok_e1 and ok_e2


def run_cycle_ivc(e1: EllipticCurve, e2: EllipticCurve, steps: int, z0: int = 7) -> Tuple[IVCAccumulator, bool]:
    """Accumulate commitments to `steps` iterations, alternating between the two curves."""
    acc = IVCAccumulator(0, z0 % e1.p, e1.generator, e2.generator, 1, 1)
    for step in range(1, steps + 1):
        # Application step function F(z) = (z^2 + step) mod p
        acc.state_z = (acc.state_z * acc.state_z + step) % e1.p
        # Step commitment on E_1 (scalar in F_q)
        w1 = (acc.state_z % (e1.order - 1)) + 1
        c1_step = e1.mul(w1, e1.generator)
        r1 = _challenge("e1", step, acc.comm_e1, c1_step, e1.order)
        acc.comm_e1 = e1.add(acc.comm_e1, e1.mul(r1, c1_step))
        acc.scalar_e1 = (acc.scalar_e1 + r1 * w1) % e1.order

        # E_1's folding check is native in E_2's scalar field F_p, so the coordinates of the
        # new accumulator (x, y in F_p) are committed as a scalar on E_2
        x, y = _coordinates(acc.comm_e1)
        w2 = (x + 2 * y) % e2.order or 1
        c2_step = e2.mul(w2, e2.generator)
        r2 = _challenge("e2", step, acc.comm_e2, c2_step, e2.order)
        acc.comm_e2 = e2.add(acc.comm_e2, e2.mul(r2, c2_step))
        acc.scalar_e2 = (acc.scalar_e2 + r2 * w2) % e2.order
        acc.step = step
    return acc, decide(e1, e2, acc)


def estimate_verifier_constraints(scalar_bits: int, limb_bits: int = 64) -> Dict[str, int]:
    """Estimate R1CS constraints for 1 recursive elliptic-curve scalar-mul verifier step.

    Both count 1.5 * bits point operations of 4 field muls each, plus 2 * bits for the scalar.
    Native cycle-of-curves: each field mul = 1 constraint.
    Non-native arithmetic with L = ceil(bits / limb_bits) limbs: each field mul = 2 * L^2
    (limb product and modular quotient) + 12 * L (carry and range checks), and the scalar
    bits cost L times as much.
    """
    limbs = (scalar_bits + limb_bits - 1) // limb_bits
    native_mul = 1
    non_native_mul = limbs * limbs * 2 + limbs * 12  # product + quotient reduction + carry/range checks

    # 1 EC scalar multiplication of length `scalar_bits`: ~scalar_bits doublings + scalar_bits/2 additions
    ec_muls_per_scalar_mul = int(scalar_bits * 1.5 * 4)  # ~4 field muls per affine add/dbl
    native_step = ec_muls_per_scalar_mul * native_mul + 2 * scalar_bits
    non_native_step = ec_muls_per_scalar_mul * non_native_mul + 2 * scalar_bits * limbs
    return {
        "scalar_bits": scalar_bits,
        "limbs": limbs,
        "native_constraints": native_step,
        "non_native_constraints": non_native_step,
        "overhead_factor": round(non_native_step / native_step, 1),
    }


def run_benchmarks() -> Dict[str, object]:
    t0 = time.perf_counter()
    e1, e2 = find_curve_2cycle(start_p=191)
    cycle_find_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    ivc_rows: List[Dict[str, object]] = []
    for steps in (4, 8, 16, 32, 64):
        ts = time.perf_counter()
        acc, ok = run_cycle_ivc(e1, e2, steps)
        assert ok
        ivc_rows.append(
            {
                "steps": steps,
                "elapsed_ms": round((time.perf_counter() - ts) * 1000.0, 3),
                "decider_msm_points": 2,  # constant O(1) independent of IVC depth
                "verified": ok,
            }
        )

    constraint_rows = [estimate_verifier_constraints(bits) for bits in (128, 192, 256, 384)]

    return {
        "cycle": {
            "e1": {"name": e1.name, "p": e1.p, "b": e1.b, "order_q": e1.order},
            "e2": {"name": e2.name, "q": e2.p, "b": e2.b, "order_p": e2.order},
            "find_ms": cycle_find_ms,
        },
        "ivc_rows": ivc_rows,
        "constraint_rows": constraint_rows,
    }


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    grouped_bar_chart(
        title="Recursive Verifier Constraints: Cycle of Curves vs. Non-Native Arithmetic",
        subtitle="R1CS constraints per EC scalar multiplication inside recursive circuit (64-bit limbs)",
        categories=[f"{r['scalar_bits']}-bit" for r in res["constraint_rows"]],
        series=[
            ("Cycle of Curves (Native)", [r["native_constraints"] for r in res["constraint_rows"]]),
            ("Single Curve (Non-Native)", [r["non_native_constraints"] for r in res["constraint_rows"]]),
        ],
        y_label="R1CS Constraints",
        out_path=out_dir / "cycle_vs_non_native_constraints.svg",
    )

    bar_chart(
        title="Cycle-of-Curves IVC Prover Time vs. Recursion Depth",
        subtitle="Alternating MiniPallas/MiniVesta folding with O(1) final decider verification",
        labels=[f"{r['steps']} steps" for r in res["ivc_rows"]],
        values=[r["elapsed_ms"] for r in res["ivc_rows"]],
        y_label="Prover Time (ms)",
        out_path=out_dir / "ivc_depth_scaling.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
