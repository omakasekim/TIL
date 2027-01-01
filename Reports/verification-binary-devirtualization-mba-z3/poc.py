#!/usr/bin/env python3
"""Binary Devirtualization & Mixed Boolean-Arithmetic (MBA) Deobfuscation.

Implements from scratch using only Python's standard library:
1. Custom obfuscated stack-based VM interpreter whose bytecode handlers
   execute 32-bit Mixed Boolean-Arithmetic (MBA) obfuscated expressions
   (combining +, -, *, &, |, ^, ~ over Z/2^32Z).
2. Genuine SiMBA / Linear-MBA Algebraic Synthesizer: evaluates a black-box
   bitvector expression on the 2^k Boolean truth-table corners {0, 1}^k
   (for k <= 3 variables), inverts the Walsh/truth-table basis via exact
   Mobius transform over Z/2^32Z to recover the canonical linear form
   (e.g., collapsing a 27-node MBA into `x + y`).
3. Devirtualizer: runs the bytecode on symbols with every handler deobfuscated,
   which yields one clean expression.
4. Bitvector Equivalence Check: compares obfuscated and recovered expressions on
   every small input and 2,000 random 32-bit vectors, and benchmarks VM execution
   vs. devirtualized execution.
"""

from __future__ import annotations

import ast
import itertools
import json
import random
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

MASK32 = 0xFFFFFFFF


def u32(x: int) -> int:
    return x & MASK32


def s32(x: int) -> int:
    v = x & MASK32
    return v - (1 << 32) if v >= (1 << 31) else v


# --- MBA Obfuscated Expressions (32-bit bitvectors) ---


def compile_mba(expr: str, num_vars: int) -> Callable[[Tuple[int, ...]], int]:
    """Compile an expression over x, y, z to a 32-bit function of a value tuple."""
    names = ", ".join(VAR_NAMES[:num_vars])
    raw = eval(f"lambda {names}: {expr}", {"__builtins__": {}})  # only the fixed expressions of this file
    return lambda v: u32(raw(*v))


def count_ast_nodes(expr: str) -> int:
    """Operators plus operands of an expression."""
    tree = ast.parse(expr, mode="eval")
    return sum(isinstance(n, (ast.BinOp, ast.UnaryOp, ast.Name, ast.Constant)) for n in ast.walk(tree))


VAR_NAMES = ("x", "y", "z")

# x + y: (x ^ y) + 2*(x & y) == x + y, and (x | y) - (x ^ y) - (x & y) == 0
MBA_ADD = "(x ^ y) + 2*(x & y) + 3*(x | y) - 3*(x ^ y) - 3*(x & y)"
# x - y
MBA_SUB = "(x ^ y) - 2*(~x & y)"
# x ^ y: 2*(x | y) - (x + y) == x ^ y, with the sum hidden as above
MBA_XOR = "2*(x | y) - ((x ^ y) + 2*(x & y))"
# 3*x - 2*y + 5: (x | y) + (x & y) == x + y, and (x ^ y) - (x | y) + (x & y) == 0
MBA_AFFINE = "3*((x | y) + (x & y)) - 5*y + 5 + 2*((x ^ y) - (x | y) + (x & y))"
# x + y - z: the subtraction identity applied to a hidden sum
MBA_3VAR = "(((x ^ y) + 2*(x & y)) ^ z) - 2*(~((x ^ y) + 2*(x & y)) & z)"


@dataclass(frozen=True)
class MBABenchmark:
    name: str
    num_vars: int
    obf_expr: str
    expected_canonical: str

    @property
    def obf_ast_nodes(self) -> int:
        return count_ast_nodes(self.obf_expr)

    @property
    def obf_fn(self) -> Callable[[Tuple[int, ...]], int]:
        return compile_mba(self.obf_expr, self.num_vars)


BENCHMARKS: List[MBABenchmark] = [
    MBABenchmark("mba_add", 2, MBA_ADD, "x + y"),
    MBABenchmark("mba_sub", 2, MBA_SUB, "x - y"),
    MBABenchmark("mba_xor", 2, MBA_XOR, "x ^ y"),
    MBABenchmark("mba_affine", 2, MBA_AFFINE, "3*x - 2*y + 5"),
    MBABenchmark("mba_3var", 3, MBA_3VAR, "x + y - z"),
]


# --- Genuine SiMBA Linear-MBA Deobfuscator (Mobius Inversion over Z/2^32Z) ---


@dataclass
class DeobfuscatedExpr:
    const_term: int
    basis_terms: List[Tuple[int, int]]  # (conjunction_mask, signed_coeff)
    ast_nodes: int
    pretty: str

    def evaluate(self, vals: Tuple[int, ...]) -> int:
        acc = self.const_term
        for mask, coeff in self.basis_terms:
            term = MASK32
            for bit in range(len(vals)):
                if (mask >> bit) & 1:
                    term &= vals[bit]
            acc = u32(acc + coeff * term)
        return acc


def _format_conj(mask: int, var_names: Tuple[str, ...]) -> str:
    parts = [var_names[i] for i in range(len(var_names)) if (mask >> i) & 1]
    return parts[0] if len(parts) == 1 else f"({' & '.join(parts)})"


def simba_deobfuscate(fn: Callable[[Tuple[int, ...]], int], num_vars: int) -> DeobfuscatedExpr:
    """SiMBA (Simplifying Linear MBA) algorithm:
    1. Evaluate fn on all 2^k Boolean corner inputs b in {0, 1}^k.
    2. Extract constant c_0 = fn(0, ..., 0).
    3. Apply exact Mobius inversion over Z/2^32Z on f(b) - c_0 to obtain
       unique integer coefficients a_S for every bitwise conjunction AND_{i in S} x_i.
    4. Recognize canonical forms (e.g. a_{x}=1, a_{y}=1, a_{x&y}=-2 => x ^ y).
    """
    n_corners = 1 << num_vars
    table = [0] * n_corners
    for mask in range(n_corners):
        inp = tuple((mask >> i) & 1 for i in range(num_vars))
        table[mask] = fn(inp)

    c0 = s32(table[0])
    # Subtract constant term mod 2^32
    f_vals = [u32(table[m] - table[0]) for m in range(n_corners)]

    # Fast Mobius inversion over Z/2^32Z: a[S] = sum_{T subset S} (-1)^(|S|-|T|) f[T]
    coeffs = list(f_vals)
    for i in range(num_vars):
        bit = 1 << i
        for mask in range(n_corners):
            if mask & bit:
                coeffs[mask] = u32(coeffs[mask] - coeffs[mask ^ bit])

    terms: List[Tuple[int, int]] = []
    for mask in range(1, n_corners):
        sc = s32(coeffs[mask])
        if sc != 0:
            terms.append((mask, sc))

    # Pretty-print & detect exact XOR pattern (1*x + 1*y - 2*(x&y))
    var_names = VAR_NAMES[:num_vars]
    if c0 == 0 and terms == [(1, 1), (2, 1), (3, -2)]:
        pretty = "x ^ y"
    else:
        pieces: List[str] = []
        for mask, sc in terms:
            cname = _format_conj(mask, var_names)
            if sc == 1:
                pieces.append(f"+ {cname}")
            elif sc == -1:
                pieces.append(f"- {cname}")
            elif sc > 0:
                pieces.append(f"+ {sc}*{cname}")
            else:
                pieces.append(f"- {-sc}*{cname}")
        if c0 != 0:
            pieces.append(f"+ {c0}" if c0 > 0 else f"- {-c0}")
        pretty = " ".join(pieces).lstrip("+ ").strip() or "0"

    return DeobfuscatedExpr(const_term=c0, basis_terms=terms, ast_nodes=count_ast_nodes(pretty), pretty=pretty)


def verify_bitvector_equivalence(
    obf_fn: Callable[[Tuple[int, ...]], int],
    simp: DeobfuscatedExpr,
    num_vars: int,
    rng: random.Random,
) -> Tuple[bool, int]:
    """Test equivalence on every small input (6-bit values for 2 variables, 4-bit for 3) plus
    2,000 random 32-bit vectors. Returns (equivalent, checks_run). This is a test, not a proof.
    """
    checks = 0
    for small in itertools.product(range(64 if num_vars == 2 else 16), repeat=num_vars):
        checks += 1
        if obf_fn(small) != simp.evaluate(small):
            return False, checks

    for _ in range(2000):
        inp = tuple(rng.getrandbits(32) for _ in range(num_vars))
        checks += 1
        if obf_fn(inp) != simp.evaluate(inp):
            return False, checks
    return True, checks


# --- Obfuscated Stack VM vs. Devirtualized Execution ---


HANDLERS: Dict[str, Callable[[Tuple[int, ...]], int]] = {
    "MBA_ADD": compile_mba(MBA_ADD, 2),
    "MBA_SUB": compile_mba(MBA_SUB, 2),
    "MBA_XOR": compile_mba(MBA_XOR, 2),
}

# Bytecode computing (x + y) ^ (x - y)
PROGRAM: List[Tuple[str, str]] = [
    ("PUSH", "x"), ("PUSH", "y"), ("MBA_ADD", ""),
    ("PUSH", "x"), ("PUSH", "y"), ("MBA_SUB", ""),
    ("MBA_XOR", ""), ("HALT", ""),
]


def run_obfuscated_vm(x: int, y: int, program: List[Tuple[str, str]] = PROGRAM) -> int:
    """Interpret the bytecode through the obfuscated MBA handlers."""
    env = {"x": u32(x), "y": u32(y)}
    stack: List[int] = []
    pc = 0
    while pc < len(program):
        op, arg = program[pc]
        pc += 1
        if op == "PUSH":
            stack.append(env[arg])
        elif op == "HALT":
            break
        else:
            b, a = stack.pop(), stack.pop()
            stack.append(HANDLERS[op]((a, b)))
    return stack[-1]


def devirtualize(program: List[Tuple[str, str]]) -> str:
    """Lift bytecode to one expression: run it on symbols, with every handler deobfuscated."""
    stack: List[str] = []
    for op, arg in program:
        if op == "PUSH":
            stack.append(arg)
        elif op == "HALT":
            break
        else:
            b, a = stack.pop(), stack.pop()
            operands = {"x": a, "y": b}
            body = simba_deobfuscate(HANDLERS[op], 2).pretty
            stack.append("(" + re.sub("[xy]", lambda m: operands[m.group()], body) + ")")
    return stack[-1]


_DEVIRTUALIZED = compile_mba(devirtualize(PROGRAM), 2)


def run_devirtualized_native(x: int, y: int) -> int:
    """The lifted expression, without interpreter or MBA handlers."""
    return _DEVIRTUALIZED((x, y))


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    rows: List[Dict[str, object]] = []

    for bm in BENCHMARKS:
        obf_fn = bm.obf_fn
        t0 = time.perf_counter()
        simp = simba_deobfuscate(obf_fn, bm.num_vars)
        synth_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        equiv, checks = verify_bitvector_equivalence(obf_fn, simp, bm.num_vars, rng)
        ver_ms = (time.perf_counter() - t0) * 1000.0
        assert equiv

        rows.append(
            {
                "name": bm.name,
                "obf_nodes": bm.obf_ast_nodes,
                "simp_nodes": simp.ast_nodes,
                "reduction_pct": round((1.0 - simp.ast_nodes / bm.obf_ast_nodes) * 100.0, 1),
                "canonical": simp.pretty,
                "synth_ms": round(synth_ms, 4),
                "verify_ms": round(ver_ms, 2),
                "checks": checks,
                "equivalent": equiv,
            }
        )

    # Benchmark VM vs Devirtualized throughput over 5,000 invocations
    pairs = [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(5000)]
    t0 = time.perf_counter()
    vm_out = [run_obfuscated_vm(a, b) for a, b in pairs]
    vm_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    nat_out = [run_devirtualized_native(a, b) for a, b in pairs]
    nat_ms = (time.perf_counter() - t0) * 1000.0
    assert vm_out == nat_out

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="SiMBA Algebraic Deobfuscation: AST Node Compression",
        subtitle="Obfuscated 32-bit MBA expression size vs. canonical recovered form",
        categories=[str(r["name"]) for r in rows],
        series=[
            ("Obfuscated AST Nodes", [float(r["obf_nodes"]) for r in rows]),
            ("Deobfuscated Nodes", [float(r["simp_nodes"]) for r in rows]),
        ],
        y_label="AST Nodes",
        out_path=charts_dir / "mba_ast_compression.svg",
    )

    bar_chart(
        title="Obfuscated MBA-VM vs. Devirtualized Execution Time (5,000 Calls)",
        subtitle="Exact bit-for-bit output equivalence verified across all 5,000 random 32-bit inputs",
        labels=["Obfuscated MBA-VM", "Devirtualized Native"],
        values=[round(vm_ms, 2), round(nat_ms, 2)],
        y_label="Execution Time (ms)",
        out_path=charts_dir / "devirt_speedup.svg",
    )

    return {
        "mba_benchmarks": rows,
        "devirtualized_expr": devirtualize(PROGRAM),
        "vm_ms": round(vm_ms, 2),
        "devirt_ms": round(nat_ms, 2),
        "devirt_speedup": round(vm_ms / max(nat_ms, 1e-6), 2),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
