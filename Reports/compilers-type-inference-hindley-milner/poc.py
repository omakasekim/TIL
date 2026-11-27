#!/usr/bin/env python3
"""Masters-Y1 Module 09: Hindley-Milner Type Inference (Algorithm W).

Implements full Damas-Milner Algorithm W for a polymorphic lambda calculus:
- AST: Var, Abs, App, Let (let-polymorphism), IntLit, BoolLit, If, Pair
- Types: TVar, TCon (Int, Bool), TFun (a -> b), TPair (a * b)
- Polytypes (Type Schemes): forall a1..an . tau
- Robinson Unification with Occurs Check (rejects infinite types like a = a -> b)
- Generalization (`gen`) & Instantiation (`inst`) with fresh type variables
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set, Tuple, Union

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


# ---------------------------------------------------------------------------
# Types & Schemes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TVar:
    name: str

@dataclass(frozen=True)
class TCon:
    name: str

@dataclass(frozen=True)
class TFun:
    arg: Type
    ret: Type

@dataclass(frozen=True)
class TPair:
    fst: Type
    snd: Type

Type = Union[TVar, TCon, TFun, TPair]


@dataclass(frozen=True)
class Scheme:
    quantified: Tuple[str, ...]
    body: Type


Subst = Dict[str, Type]


class TypeErrorHM(Exception):
    """Raised on unification mismatch, occurs-check failure, or unbound variable."""


def ftv_type(t: Type) -> Set[str]:
    if isinstance(t, TVar):
        return {t.name}
    if isinstance(t, TCon):
        return set()
    if isinstance(t, TFun):
        return ftv_type(t.arg) | ftv_type(t.ret)
    return ftv_type(t.fst) | ftv_type(t.snd)


def ftv_scheme(s: Scheme) -> Set[str]:
    return ftv_type(s.body) - set(s.quantified)


def ftv_env(env: Dict[str, Scheme]) -> Set[str]:
    out: Set[str] = set()
    for sc in env.values():
        out |= ftv_scheme(sc)
    return out


def apply_type(subst: Subst, t: Type) -> Type:
    if isinstance(t, TVar):
        return subst.get(t.name, t)
    if isinstance(t, TCon):
        return t
    if isinstance(t, TFun):
        return TFun(apply_type(subst, t.arg), apply_type(subst, t.ret))
    return TPair(apply_type(subst, t.fst), apply_type(subst, t.snd))


def apply_scheme(subst: Subst, s: Scheme) -> Scheme:
    trimmed = {k: v for k, v in subst.items() if k not in s.quantified}
    return Scheme(s.quantified, apply_type(trimmed, s.body))


def apply_env(subst: Subst, env: Dict[str, Scheme]) -> Dict[str, Scheme]:
    return {k: apply_scheme(subst, v) for k, v in env.items()}


def compose_subst(s1: Subst, s2: Subst) -> Subst:
    composed = {k: apply_type(s1, v) for k, v in s2.items()}
    composed.update(s1)
    return composed


def type_size(t: Type) -> int:
    if isinstance(t, (TVar, TCon)):
        return 1
    if isinstance(t, TFun):
        return 1 + type_size(t.arg) + type_size(t.ret)
    return 1 + type_size(t.fst) + type_size(t.snd)


def format_type(t: Type) -> str:
    if isinstance(t, TVar):
        return t.name
    if isinstance(t, TCon):
        return t.name
    if isinstance(t, TFun):
        left = f"({format_type(t.arg)})" if isinstance(t.arg, TFun) else format_type(t.arg)
        return f"{left} -> {format_type(t.ret)}"
    return f"({format_type(t.fst)}, {format_type(t.snd)})"


# ---------------------------------------------------------------------------
# AST
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Var:
    name: str

@dataclass(frozen=True)
class IntLit:
    value: int

@dataclass(frozen=True)
class BoolLit:
    value: bool

@dataclass(frozen=True)
class Abs:
    param: str
    body: Expr

@dataclass(frozen=True)
class App:
    fn: Expr
    arg: Expr

@dataclass(frozen=True)
class Let:
    name: str
    value: Expr
    body: Expr

@dataclass(frozen=True)
class If:
    cond: Expr
    then_branch: Expr
    else_branch: Expr

@dataclass(frozen=True)
class Pair:
    fst: Expr
    snd: Expr

Expr = Union[Var, IntLit, BoolLit, Abs, App, Let, If, Pair]


def ast_size(e: Expr) -> int:
    if isinstance(e, (Var, IntLit, BoolLit)):
        return 1
    if isinstance(e, Abs):
        return 1 + ast_size(e.body)
    if isinstance(e, App):
        return 1 + ast_size(e.fn) + ast_size(e.arg)
    if isinstance(e, Let):
        return 1 + ast_size(e.value) + ast_size(e.body)
    if isinstance(e, If):
        return 1 + ast_size(e.cond) + ast_size(e.then_branch) + ast_size(e.else_branch)
    return 1 + ast_size(e.fst) + ast_size(e.snd)


# ---------------------------------------------------------------------------
# Algorithm W Engine
# ---------------------------------------------------------------------------

class Inferencer:
    def __init__(self) -> None:
        self.fresh_count = 0
        self.unify_steps = 0

    def fresh(self) -> TVar:
        self.fresh_count += 1
        return TVar(f"t{self.fresh_count}")

    def bind(self, var_name: str, t: Type) -> Subst:
        if isinstance(t, TVar) and t.name == var_name:
            return {}
        if var_name in ftv_type(t):
            raise TypeErrorHM(f"Occurs check failed: {var_name} in {format_type(t)}")
        return {var_name: t}

    def unify(self, t1: Type, t2: Type) -> Subst:
        self.unify_steps += 1
        if isinstance(t1, TFun) and isinstance(t2, TFun):
            s1 = self.unify(t1.arg, t2.arg)
            s2 = self.unify(apply_type(s1, t1.ret), apply_type(s1, t2.ret))
            return compose_subst(s2, s1)
        if isinstance(t1, TPair) and isinstance(t2, TPair):
            s1 = self.unify(t1.fst, t2.fst)
            s2 = self.unify(apply_type(s1, t1.snd), apply_type(s1, t2.snd))
            return compose_subst(s2, s1)
        if isinstance(t1, TVar):
            return self.bind(t1.name, t2)
        if isinstance(t2, TVar):
            return self.bind(t2.name, t1)
        if isinstance(t1, TCon) and isinstance(t2, TCon) and t1.name == t2.name:
            return {}
        raise TypeErrorHM(f"Cannot unify {format_type(t1)} with {format_type(t2)}")

    def generalize(self, env: Dict[str, Scheme], t: Type) -> Scheme:
        quant = tuple(sorted(ftv_type(t) - ftv_env(env)))
        return Scheme(quant, t)

    def instantiate(self, scheme: Scheme) -> Type:
        subst = {q: self.fresh() for q in scheme.quantified}
        return apply_type(subst, scheme.body)

    def infer(self, env: Dict[str, Scheme], expr: Expr) -> Tuple[Subst, Type]:
        if isinstance(expr, IntLit):
            return {}, TCon("Int")
        if isinstance(expr, BoolLit):
            return {}, TCon("Bool")
        if isinstance(expr, Var):
            if expr.name not in env:
                raise TypeErrorHM(f"Unbound variable: {expr.name}")
            return {}, self.instantiate(env[expr.name])
        if isinstance(expr, Abs):
            tv = self.fresh()
            env2 = dict(env)
            env2[expr.param] = Scheme((), tv)
            s1, t1 = self.infer(env2, expr.body)
            return s1, TFun(apply_type(s1, tv), t1)
        if isinstance(expr, App):
            tv = self.fresh()
            s1, t1 = self.infer(env, expr.fn)
            s2, t2 = self.infer(apply_env(s1, env), expr.arg)
            s3 = self.unify(apply_type(s2, t1), TFun(t2, tv))
            return compose_subst(s3, compose_subst(s2, s1)), apply_type(s3, tv)
        if isinstance(expr, Let):
            s1, t1 = self.infer(env, expr.value)
            env1 = apply_env(s1, env)
            scheme = self.generalize(env1, t1)
            env2 = dict(env1)
            env2[expr.name] = scheme
            s2, t2 = self.infer(env2, expr.body)
            return compose_subst(s2, s1), t2
        if isinstance(expr, If):
            s1, t_cond = self.infer(env, expr.cond)
            s2 = self.unify(t_cond, TCon("Bool"))
            s12 = compose_subst(s2, s1)
            s3, t_then = self.infer(apply_env(s12, env), expr.then_branch)
            s123 = compose_subst(s3, s12)
            s4, t_else = self.infer(apply_env(s123, env), expr.else_branch)
            s5 = self.unify(apply_type(s4, t_then), t_else)
            return compose_subst(s5, compose_subst(s4, s123)), apply_type(s5, t_else)
        # Pair
        s1, t1 = self.infer(env, expr.fst)
        s2, t2 = self.infer(apply_env(s1, env), expr.snd)
        return compose_subst(s2, s1), TPair(apply_type(s2, t1), t2)


def make_let_pair_chain(depth: int) -> Expr:
    """Classic HM polymorphism benchmark: let f1 = \\x.(x,x) in let f2 = \\x.f1(f1 x) ..."""
    body: Expr = Var(f"p{depth}")
    for d in range(depth, 0, -1):
        if d == 1:
            rhs: Expr = Abs("x", Pair(Var("x"), Var("x")))
        else:
            prev = f"p{d - 1}"
            rhs = Abs("x", App(Var(prev), App(Var(prev), Var("x"))))
        body = Let(f"p{d}", rhs, body)
    return body


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    depths = [1, 2, 3, 4]
    unify_counts, fresh_counts, ast_nodes, type_nodes = [], [], [], []
    chain_table: Dict[str, Dict[str, int]] = {}

    for d in depths:
        expr = make_let_pair_chain(d)
        inf = Inferencer()
        _, ty = inf.infer({}, expr)
        a_sz = ast_size(expr)
        t_sz = type_size(ty)
        unify_counts.append(float(inf.unify_steps))
        fresh_counts.append(float(inf.fresh_count))
        ast_nodes.append(float(a_sz))
        type_nodes.append(float(t_sz))
        chain_table[f"depth_{d}"] = {
            "ast_nodes": a_sz,
            "type_nodes": t_sz,
            "unify_steps": inf.unify_steps,
            "fresh_tvars": inf.fresh_count,
        }

    line_chart(
        title="Hindley-Milner Algorithm W: Unification & Fresh TVars vs. Let-Chain Depth",
        subtitle="Demonstrates classic let-polymorphism type expansion on nested pair-duplication chains",
        x_labels=[f"Depth {d}" for d in depths],
        series=[
            ("Unification Steps", unify_counts),
            ("Fresh Type Variables", fresh_counts),
        ],
        y_label="Count",
        out_path=out_dir / "hm_inference_scaling.svg",
    )

    grouped_bar_chart(
        title="AST Size vs. Inferred Principal Type Tree Size (Let-Polymorphism)",
        subtitle="Linear AST growth yields exponential principal type size in pathological let-chains",
        categories=[f"Depth {d}" for d in depths],
        series=[
            ("AST Nodes", ast_nodes),
            ("Inferred Type Nodes", type_nodes),
        ],
        y_label="Node Count",
        out_path=out_dir / "hm_ast_vs_type_size.svg",
    )

    return {"let_pair_chain": chain_table}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
