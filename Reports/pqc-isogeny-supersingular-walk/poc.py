#!/usr/bin/env python3
"""PhD Year 2: Supersingular Elliptic Curve Isogeny Graphs & CGL Hash Walk.

Implements exact F_{p^2} arithmetic and Velu's 2-isogeny formulas for
supersingular elliptic curves over F_{p^2} = F_p[i]/(i^2 + 1) with p = 3 (mod 4):
- Starts from the canonical supersingular curve E_0: y^2 = x^3 + x (j = 1728)
- Computes all three 2-torsion points (x_k, 0) by solving x^3 + A*x + B = 0 in F_{p^2}
- Applies Velu's 2-isogeny formula to derive the 3 adjacent supersingular curves and j-invariants
- Explores the entire supersingular 2-isogeny Ramanujan expander graph
- Implements the Charles-Goren-Lauter (CGL) non-backtracking hash walk and measures
  Total Variation Distance (TVD) mixing rate vs walk length
"""

from __future__ import annotations

import json
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


@dataclass(frozen=True)
class Fp2:
    """Element a + b*i in F_{p^2} = F_p[i]/(i^2 + 1), for p = 3 (mod 4)."""

    a: int
    b: int
    p: int

    def __add__(self, o: Fp2) -> Fp2:
        return Fp2((self.a + o.a) % self.p, (self.b + o.b) % self.p, self.p)

    def __sub__(self, o: Fp2) -> Fp2:
        return Fp2((self.a - o.a) % self.p, (self.b - o.b) % self.p, self.p)

    def __neg__(self) -> Fp2:
        return Fp2((-self.a) % self.p, (-self.b) % self.p, self.p)

    def __mul__(self, o: Fp2) -> Fp2:
        p = self.p
        return Fp2((self.a * o.a - self.b * o.b) % p, (self.a * o.b + self.b * o.a) % p, p)

    def scale(self, k: int) -> Fp2:
        return Fp2((self.a * k) % self.p, (self.b * k) % self.p, self.p)

    def is_zero(self) -> bool:
        return self.a == 0 and self.b == 0

    def inv(self) -> Fp2:
        p = self.p
        norm = (self.a * self.a + self.b * self.b) % p
        if norm == 0:
            raise ZeroDivisionError("Zero element in Fp2")
        inv_n = pow(norm, p - 2, p)
        return Fp2((self.a * inv_n) % p, (-self.b * inv_n) % p, p)

    def pow(self, e: int) -> Fp2:
        res = Fp2(1, 0, self.p)
        base = self
        while e > 0:
            if e & 1:
                res = res * base
            base = base * base
            e >>= 1
        return res

    def sqrt(self) -> Fp2 | None:
        """Compute square root in F_{p^2} using Cipolla / norm formula for p = 3 (mod 4)."""
        p = self.p
        if self.is_zero():
            return self
        # Norm N(self) = a^2 + b^2 in F_p must be a quadratic residue in F_p
        # Actually every element of F_{p^2} has norm a^2+b^2; if it's a square in F_{p^2},
        # alpha = sqrt(N(self)) in F_p exists since N(x^2) = N(x)^2!
        norm = (self.a * self.a + self.b * self.b) % p
        alpha = pow(norm, (p + 1) // 4, p)
        if (alpha * alpha) % p != norm:
            return None
        inv2 = (p + 1) // 2
        # Try x0^2 = (a + alpha)/2; if not QR in F_p, try (a - alpha)/2
        for sign_alpha in (alpha, (-alpha) % p):
            cand_sq = ((self.a + sign_alpha) * inv2) % p
            x0 = pow(cand_sq, (p + 1) // 4, p)
            if (x0 * x0) % p == cand_sq:
                if x0 == 0:
                    y0_sq = ((sign_alpha - self.a) * inv2) % p
                    y0 = pow(y0_sq, (p + 1) // 4, p)
                    r = Fp2(0, y0, p)
                else:
                    y0 = (self.b * pow((2 * x0) % p, p - 2, p)) % p
                    r = Fp2(x0, y0, p)
                if r * r == self:
                    return r
        return None


def j_invariant(A: Fp2, B: Fp2) -> Tuple[int, int]:
    """Compute j-invariant of short Weierstrass curve y^2 = x^3 + A*x + B."""
    A3 = A * A * A
    B2 = B * B
    num = A3.scale(1728 * 4)
    den = A3.scale(4) + B2.scale(27)
    j = num * den.inv()
    return (j.a, j.b)


def find_cubic_roots_fp2(A: Fp2, B: Fp2) -> List[Fp2]:
    """Find all 3 roots of x^3 + A*x + B = 0 in F_{p^2} (guaranteed to split for supersingular curves).

    Uses Cantor-Zassenhaus / polynomial gcd with x^{p^2} - x, or fast depressed cubic / root search.
    For supersingular curves over F_{p^2}, all 2-torsion is F_{p^2}-rational, so we find one root
    via deterministic Cantor-Zassenhaus on F_{p^2}[x]/(x^3 + Ax + B) and solve the remaining quadratic!
    """
    p = A.p
    zero = Fp2(0, 0, p)
    one = Fp2(1, 0, p)

    def poly_mul_mod(f: List[Fp2], g: List[Fp2]) -> List[Fp2]:
        # Multiply polynomials of degree < 3 modulo x^3 + A*x + B
        res = [zero] * 5
        for i, fi in enumerate(f):
            for j, gj in enumerate(g):
                res[i + j] = res[i + j] + fi * gj
        # Reduce x^4 = -A*x^2 - B*x, x^3 = -A*x - B
        c4 = res[4]
        res[2] = res[2] - c4 * A
        res[1] = res[1] - c4 * B
        c3 = res[3]
        res[1] = res[1] - c3 * A
        res[0] = res[0] - c3 * B
        return res[:3]

    def poly_pow_mod(base: List[Fp2], exp: int) -> List[Fp2]:
        res = [one, zero, zero]
        cur = base
        while exp > 0:
            if exp & 1:
                res = poly_mul_mod(res, cur)
            cur = poly_mul_mod(cur, cur)
            exp >>= 1
        return res

    def poly_trim(f: List[Fp2]) -> List[Fp2]:
        f = list(f)
        while len(f) > 1 and f[-1].is_zero():
            f.pop()
        return f

    def poly_gcd(f: List[Fp2], g: List[Fp2]) -> List[Fp2]:
        f, g = poly_trim(f), poly_trim(g)
        while not (len(g) == 1 and g[0].is_zero()):
            # Polynomial division f mod g
            rem = list(f)
            deg_g = len(g) - 1
            inv_lc = g[-1].inv()
            while len(rem) - 1 >= deg_g and not (len(rem) == 1 and rem[0].is_zero()):
                shift = (len(rem) - 1) - deg_g
                coef = rem[-1] * inv_lc
                for i in range(deg_g + 1):
                    rem[shift + i] = rem[shift + i] - coef * g[i]
                rem = poly_trim(rem)
            f, g = g, rem
        inv_lc = f[-1].inv()
        return [c * inv_lc for c in f]

    # Check x = 0 first
    roots: List[Fp2] = []
    if B.is_zero():
        roots.append(zero)
    else:
        cubic = [B, A, zero, one]
        exp = (p * p - 1) // 2
        # Deterministic shifts (x + s)^{(p^2-1)/2} - 1 splits distinct roots in F_{p^2}
        found_r: Fp2 | None = None
        for ca in range(p):
            for cb in (0, 1, 2, 3):
                shift = Fp2(ca, cb, p)
                # Evaluate (x + shift)^exp - 1 mod cubic
                pw = poly_pow_mod([shift, one, zero], exp)
                pw[0] = pw[0] - one
                g = poly_gcd(cubic, pw)
                if len(g) == 2:
                    found_r = -g[0]
                    break
                if len(g) == 3:
                    # Quadratic factor x^2 + u*x + v = 0 -> root via quadratic formula
                    u, v = g[1], g[0]
                    disc = u * u - v.scale(4)
                    sq = disc.sqrt()
                    if sq is not None:
                        inv2 = Fp2((p + 1) // 2, 0, p)
                        found_r = (-u + sq) * inv2
                        break
            if found_r is not None:
                break
        assert found_r is not None, "Supersingular 2-torsion must split over F_{p^2}"
        roots.append(found_r)

    # Factor out (x - r0): x^3 + A*x + B = (x - r0)(x^2 + r0*x + (r0^2 + A))
    r0 = roots[0]
    u = r0
    v = r0 * r0 + A
    disc = u * u - v.scale(4)
    sq = disc.sqrt()
    assert sq is not None
    inv2 = Fp2((p + 1) // 2, 0, p)
    r1 = (-u + sq) * inv2
    r2 = (-u - sq) * inv2
    return [r0, r1, r2]


def velu_2_isogeny(A: Fp2, B: Fp2, x0: Fp2) -> Tuple[Fp2, Fp2]:
    """Apply Velu's formula for a 2-isogeny with kernel {O, (x0, 0)} on y^2 = x^3 + Ax + B.

    For a 2-torsion point P = (x0, 0):
      g_x = 3*x0^2 + A,  g_y = 0
      v_P = g_x,  w_P = x0 * g_x
      A' = A - 5 * v_P
      B' = B - 7 * w_P
    """
    gx = (x0 * x0).scale(3) + A
    v_p = gx
    w_p = x0 * gx
    A_prime = A - v_p.scale(5)
    B_prime = B - w_p.scale(7)
    return A_prime, B_prime


def build_supersingular_2_isogeny_graph(p: int) -> Tuple[Dict[Tuple[int, int], List[Tuple[int, int]]], Dict[Tuple[int, int], Tuple[Fp2, Fp2]]]:
    """Explore the entire supersingular 2-isogeny graph over F_{p^2} starting from j=1728."""
    A0, B0 = Fp2(1, 0, p), Fp2(0, 0, p)  # y^2 = x^3 + x (supersingular for p = 3 mod 4)
    j0 = j_invariant(A0, B0)
    adj: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
    curves: Dict[Tuple[int, int], Tuple[Fp2, Fp2]] = {j0: (A0, B0)}
    queue: deque[Tuple[int, int]] = deque([j0])

    while queue:
        j_cur = queue.popleft()
        if j_cur in adj:
            continue
        A, B = curves[j_cur]
        roots = find_cubic_roots_fp2(A, B)
        neighbors: List[Tuple[int, int]] = []
        for r in roots:
            Ap, Bp = velu_2_isogeny(A, B, r)
            jp = j_invariant(Ap, Bp)
            neighbors.append(jp)
            if jp not in curves:
                curves[jp] = (Ap, Bp)
                queue.append(jp)
        adj[j_cur] = sorted(neighbors)
    return adj, curves


def cgl_hash_walk(
    adj: Dict[Tuple[int, int], List[Tuple[int, int]]],
    start_j: Tuple[int, int],
    bits: List[int],
) -> Tuple[int, int]:
    """Charles-Goren-Lauter non-backtracking walk on the 3-regular 2-isogeny graph.

    Each input bit chooses one of the 2 non-backtracking outgoing edges.
    """
    cur = start_j
    prev: Tuple[int, int] | None = None
    for bit in bits:
        nbrs = adj[cur]
        # Exclude at most one copy of prev (dual isogeny)
        choices = list(nbrs)
        if prev is not None and prev in choices:
            choices.remove(prev)
        nxt = choices[bit % len(choices)]
        prev, cur = cur, nxt
    return cur


def measure_mixing_tvd(
    adj: Dict[Tuple[int, int], List[Tuple[int, int]]],
    start_j: Tuple[int, int],
    max_steps: int,
) -> List[float]:
    """Compute exact Total Variation Distance (TVD) from uniform distribution for a
    non-backtracking random walk of length k = 1..max_steps on the supersingular graph.
    """
    nodes = list(adj.keys())
    n = len(nodes)
    uniform = 1.0 / n
    # State is directed edge (prev, cur) for non-backtracking walk
    dist: Dict[Tuple[Tuple[int, int] | None, Tuple[int, int]], float] = {(None, start_j): 1.0}
    tvds: List[float] = []

    for _ in range(max_steps):
        nxt_dist: Dict[Tuple[Tuple[int, int] | None, Tuple[int, int]], float] = {}
        for (prev, cur), prob in dist.items():
            choices = list(adj[cur])
            if prev is not None and prev in choices:
                choices.remove(prev)
            share = prob / len(choices)
            for nxt in choices:
                key = (cur, nxt)
                nxt_dist[key] = nxt_dist.get(key, 0.0) + share
        dist = nxt_dist
        # Marginal over current vertex
        marg: Dict[Tuple[int, int], float] = {v: 0.0 for v in nodes}
        for (_, cur), prob in dist.items():
            marg[cur] += prob
        tvd = 0.5 * sum(abs(p_v - uniform) for p_v in marg.values())
        tvds.append(round(tvd, 5))
    return tvds


def limiting_tvd(nodes: Sequence[Tuple[int, int]], p: int) -> float:
    """TVD from uniform of the distribution that long walks converge to.

    A vertex has weight 1 / (|Aut(E)| / 2): 1/2 at j = 1728, 1/3 at j = 0 and 1 elsewhere,
    so the limit is close to uniform but not equal to it. The weights sum to (p - 1) / 12.
    """
    special = {(1728 % p, 0): 0.5, (0, 0): 1.0 / 3.0}
    weights = [special.get(j, 1.0) for j in nodes]
    total = sum(weights)
    return round(0.5 * sum(abs(w / total - 1.0 / len(weights)) for w in weights), 5)


def graph_diameter(adj: Dict[Tuple[int, int], List[Tuple[int, int]]]) -> int:
    diam = 0
    for src in adj:
        visited: Set[Tuple[int, int]] = {src}
        q: deque[Tuple[Tuple[int, int], int]] = deque([(src, 0)])
        while q:
            u, d = q.popleft()
            if d > diam:
                diam = d
            for v in adj[u]:
                if v not in visited:
                    visited.add(v)
                    q.append((v, d + 1))
    return diam


def run_benchmarks() -> Dict[str, object]:
    primes = [107, 227, 419, 839]
    graph_rows: List[Dict[str, object]] = []
    mixing_curves: Dict[int, List[float]] = {}

    for p in primes:
        adj, _ = build_supersingular_2_isogeny_graph(p)
        start_j = (1728 % p, 0)
        diam = graph_diameter(adj)
        tvds = measure_mixing_tvd(adj, start_j, max_steps=12)
        mixing_curves[p] = tvds
        graph_rows.append(
            {
                "p": p,
                "num_vertices": len(adj),
                "approx_p_div_12": round(p / 12.0, 1),
                "diameter": diam,
                "tvd_step_4": tvds[3],
                "tvd_step_8": tvds[7],
                "tvd_step_12": tvds[11],
                "tvd_limit": limiting_tvd(list(adj), p),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Supersingular 2-Isogeny Ramanujan Expander Mixing (TVD)",
        subtitle="Total Variation Distance to uniform for non-backtracking CGL walks",
        x_labels=[f"k={k}" for k in range(1, 13)],
        series=[
            (f"p={p} (|V|={row['num_vertices']})", mixing_curves[p])
            for p, row in zip(primes, graph_rows)
        ],
        y_label="Total Variation Distance",
        out_path=charts_dir / "isogeny_mixing_tvd.svg",
    )

    bar_chart(
        title="Supersingular j-Invariant Graph Size vs Prime Characteristic p",
        subtitle="Number of supersingular isomorphism classes scales as ~p/12 + O(1)",
        labels=[f"p={r['p']}" for r in graph_rows],
        values=[float(r["num_vertices"]) for r in graph_rows],
        y_label="Supersingular Vertices |V|",
        out_path=charts_dir / "isogeny_graph_size_scaling.svg",
    )

    return {"primes": graph_rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
