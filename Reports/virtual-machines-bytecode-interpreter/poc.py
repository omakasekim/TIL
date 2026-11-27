#!/usr/bin/env python3
"""Virtual Machines: Stack-Based Bytecode Compiler & VM vs. Tree-Walking AST Interpreter.

Implements:
1. Mini-imperative AST (Assign, While, If, BinOp, Var, Const) and a Tree-Walking Interpreter.
2. Single-pass Bytecode Compiler emitting flat stack-VM instructions (PUSH, LOAD, STORE,
   ADD, SUB, MUL, MOD, LT, JMP, JMP_IF_FALSE, HALT) with backpatched jump targets.
3. Stack-Based Bytecode Virtual Machine executing the compiled instruction stream.
Benchmarks execution latency and instruction dispatch rate across loop iteration counts.
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple, Union

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

# ---------------------------------------------------------------------------
# 1. AST Nodes & Tree-Walking Interpreter
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Const:
    val: int


@dataclass(frozen=True)
class Var:
    name: str


@dataclass(frozen=True)
class BinOp:
    op: str
    left: Expr
    right: Expr


Expr = Union[Const, Var, BinOp]


@dataclass(frozen=True)
class Assign:
    name: str
    expr: Expr


@dataclass(frozen=True)
class While:
    cond: Expr
    body: List[Stmt]


Stmt = Union[Assign, While]


def eval_expr(expr: Expr, env: Dict[str, int]) -> int:
    if isinstance(expr, Const):
        return expr.val
    if isinstance(expr, Var):
        return env[expr.name]
    lv = eval_expr(expr.left, env)
    rv = eval_expr(expr.right, env)
    if expr.op == "+":
        return lv + rv
    if expr.op == "-":
        return lv - rv
    if expr.op == "*":
        return lv * rv
    if expr.op == "%":
        return lv % rv
    if expr.op == "<":
        return 1 if lv < rv else 0
    raise ValueError(f"Unknown op {expr.op}")


def run_ast(stmts: List[Stmt], env: Dict[str, int]) -> Dict[str, int]:
    for st in stmts:
        if isinstance(st, Assign):
            env[st.name] = eval_expr(st.expr, env)
        elif isinstance(st, While):
            while eval_expr(st.cond, env):
                run_ast(st.body, env)
    return env


# ---------------------------------------------------------------------------
# 2. Bytecode Compiler & Stack-Based Virtual Machine
# ---------------------------------------------------------------------------

OP_PUSH = 0
OP_LOAD = 1
OP_STORE = 2
OP_ADD = 3
OP_SUB = 4
OP_MUL = 5
OP_MOD = 6
OP_LT = 7
OP_JMP = 8
OP_JMP_IF_FALSE = 9
OP_HALT = 10

BINOP_MAP = {"+": OP_ADD, "-": OP_SUB, "*": OP_MUL, "%": OP_MOD, "<": OP_LT}


class BytecodeCompiler:
    def __init__(self) -> None:
        self.code: List[Tuple[int, int]] = []
        self.slots: Dict[str, int] = {}

    def _slot(self, name: str) -> int:
        if name not in self.slots:
            self.slots[name] = len(self.slots)
        return self.slots[name]

    def _emit_expr(self, expr: Expr) -> None:
        if isinstance(expr, Const):
            self.code.append((OP_PUSH, expr.val))
        elif isinstance(expr, Var):
            self.code.append((OP_LOAD, self._slot(expr.name)))
        else:
            self._emit_expr(expr.left)
            self._emit_expr(expr.right)
            self.code.append((BINOP_MAP[expr.op], 0))

    def _emit_stmts(self, stmts: List[Stmt]) -> None:
        for st in stmts:
            if isinstance(st, Assign):
                self._emit_expr(st.expr)
                self.code.append((OP_STORE, self._slot(st.name)))
            elif isinstance(st, While):
                loop_start = len(self.code)
                self._emit_expr(st.cond)
                jmp_idx = len(self.code)
                self.code.append((OP_JMP_IF_FALSE, 0))
                self._emit_stmts(st.body)
                self.code.append((OP_JMP, loop_start))
                self.code[jmp_idx] = (OP_JMP_IF_FALSE, len(self.code))

    def compile(self, stmts: List[Stmt]) -> Tuple[List[Tuple[int, int]], Dict[str, int]]:
        self._emit_stmts(stmts)
        self.code.append((OP_HALT, 0))
        return self.code, self.slots


def run_vm(code: List[Tuple[int, int]], num_locals: int) -> Tuple[List[int], int]:
    """Execute flat bytecode instructions on an operand stack, returning (locals, instr_count)."""
    stack: List[int] = []
    push = stack.append
    pop = stack.pop
    locs = [0] * num_locals
    ip = 0
    executed = 0

    while True:
        op, arg = code[ip]
        ip += 1
        executed += 1
        if op == 1:  # OP_LOAD (hottest)
            push(locs[arg])
        elif op == 0:  # OP_PUSH
            push(arg)
        elif op == 2:  # OP_STORE
            locs[arg] = pop()
        elif op == 3:  # OP_ADD
            b = pop()
            stack[-1] += b
        elif op == 6:  # OP_MOD
            b = pop()
            stack[-1] %= b
        elif op == 7:  # OP_LT
            b = pop()
            stack[-1] = 1 if stack[-1] < b else 0
        elif op == 8:  # OP_JMP
            ip = arg
        elif op == 9:  # OP_JMP_IF_FALSE
            if pop() == 0:
                ip = arg
        elif op == 4:  # OP_SUB
            b = pop()
            stack[-1] -= b
        elif op == 5:  # OP_MUL
            b = pop()
            stack[-1] *= b
        elif op == 10:  # OP_HALT
            return locs, executed


def build_fib_mod_program(n: int) -> List[Stmt]:
    """Iterative modular Fibonacci sum: computes sum_{i=0..n-1} fib(i) mod 1000000007."""
    return [
        Assign("a", Const(0)),
        Assign("b", Const(1)),
        Assign("acc", Const(0)),
        Assign("i", Const(0)),
        While(
            BinOp("<", Var("i"), Const(n)),
            [
                Assign("acc", BinOp("%", BinOp("+", Var("acc"), Var("a")), Const(1000000007))),
                Assign("nxt", BinOp("%", BinOp("+", Var("a"), Var("b")), Const(1000000007))),
                Assign("a", Var("b")),
                Assign("b", Var("nxt")),
                Assign("i", BinOp("+", Var("i"), Const(1))),
            ],
        ),
    ]


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    iters = [500, 1500, 3000, 6000]
    ast_ms: List[float] = []
    vm_ms: List[float] = []
    last_ops = 0

    for n in iters:
        prog = build_fib_mod_program(n)
        code, slots = BytecodeCompiler().compile(prog)

        t0 = time.perf_counter()
        env = run_ast(prog, {})
        ast_ms.append(round((time.perf_counter() - t0) * 1000.0, 3))

        t1 = time.perf_counter()
        locs, ops = run_vm(code, len(slots))
        vm_ms.append(round((time.perf_counter() - t1) * 1000.0, 3))
        last_ops = ops
        assert env["acc"] == locs[slots["acc"]]

    speedup = round(ast_ms[-1] / max(vm_ms[-1], 1e-6), 2)

    line_chart(
        title="Interpreter Scaling: Tree-Walking AST vs. Stack Bytecode VM",
        subtitle=f"Linear O(N) execution across {last_ops:,} compiled VM instructions vs. recursive AST dispatch",
        x_labels=[f"N={n}" for n in iters],
        series=[("AST Tree-Walker (ms)", ast_ms), ("Stack Bytecode VM (ms)", vm_ms)],
        y_label="Execution Time (ms)",
        out_path=out_dir / "vm_vs_ast_scaling.svg",
    )

    bar_chart(
        title="Execution Time at N=6,000 Loop Iterations",
        subtitle=f"Compiled flat bytecode executes {last_ops:,} VM instructions with indexed local slots",
        labels=["AST Tree-Walker", "Stack Bytecode VM"],
        values=[ast_ms[-1], vm_ms[-1]],
        y_label="Elapsed Time (ms, lower is better)",
        out_path=out_dir / "vm_speedup_comparison.svg",
        colors=["#f43f5e", "#34d399"],
    )

    return {
        "iterations": iters,
        "ast_ms": ast_ms,
        "vm_ms": vm_ms,
        "vm_speedup_at_6000": speedup,
        "vm_instructions_at_6000": last_ops,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
