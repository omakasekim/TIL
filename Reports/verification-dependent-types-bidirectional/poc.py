#!/usr/bin/env python3
"""PhD Year 2: Bidirectional Dependent Type Checking with Normalization-by-Evaluation (NbE).

Implements a Martin-Lof-style dependently typed lambda calculus:
- Syntax: Type (U), Var, Pi(x: A, B), Lam(x, body), App(f, a), Ann(e, T),
  Nat, Zero, Succ(n), NatElim(P, z, s, n), Eq(A, x, y), Refl(x)
- Normalization-by-Evaluation (NbE): evaluates terms into semantic values with
  closures and neutral terms, quotes back to beta-normal forms, and checks
  definitional equality via structural conversion at De Bruijn levels
- Bidirectional type checking: `infer` (synthesis) and `check` (checking)
  supporting type-level computation (e.g., proving add 4 4 == 8 by Refl!)
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Dict, List, Tuple, Union

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


# ---------------------------------------------------------------------------
# Surface / Core AST
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class UType:
    """Universe Type (U)."""


@dataclass(frozen=True)
class Var:
    name: str


@dataclass(frozen=True)
class Pi:
    param: str
    dom: Term
    cod: Term


@dataclass(frozen=True)
class Lam:
    param: str
    body: Term


@dataclass(frozen=True)
class App:
    fn: Term
    arg: Term


@dataclass(frozen=True)
class Ann:
    term: Term
    ty: Term


@dataclass(frozen=True)
class Nat:
    """Natural numbers type."""


@dataclass(frozen=True)
class Zero:
    """Natural number 0."""


@dataclass(frozen=True)
class Succ:
    pred: Term


@dataclass(frozen=True)
class NatElim:
    motive: Term  # Nat -> Type
    base: Term  # motive Zero
    step: Term  # Pi (k : Nat). motive k -> motive (Succ k)
    target: Term  # Nat


@dataclass(frozen=True)
class Eq:
    ty: Term
    lhs: Term
    rhs: Term


@dataclass(frozen=True)
class Refl:
    val: Term


Term = Union[UType, Var, Pi, Lam, App, Ann, Nat, Zero, Succ, NatElim, Eq, Refl]


# ---------------------------------------------------------------------------
# Semantic Domain for NbE
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Closure:
    env: Dict[str, Val]
    param: str
    body: Term


@dataclass(frozen=True)
class VType:
    """Semantic universe value."""


@dataclass(frozen=True)
class VPi:
    dom: Val
    cod: Closure


@dataclass(frozen=True)
class VLam:
    clos: Closure


@dataclass(frozen=True)
class VNat:
    """Semantic Nat type value."""


@dataclass(frozen=True)
class VZero:
    """Semantic zero value."""


@dataclass(frozen=True)
class VSucc:
    pred: Val


@dataclass(frozen=True)
class VEq:
    ty: Val
    lhs: Val
    rhs: Val


@dataclass(frozen=True)
class VRefl:
    val: Val


@dataclass(frozen=True)
class NVar:
    level: int


@dataclass(frozen=True)
class NApp:
    fn: Neutral
    arg: Val


@dataclass(frozen=True)
class NNatElim:
    motive: Val
    base: Val
    step: Val
    target: Neutral


Neutral = Union[NVar, NApp, NNatElim]


@dataclass(frozen=True)
class VNeutral:
    neu: Neutral


Val = Union[VType, VPi, VLam, VNat, VZero, VSucc, VEq, VRefl, VNeutral]


class DepTypeError(Exception):
    """Raised on bidirectional type-checking or conversion failure."""


def _mentions(term: Term, name: str) -> bool:
    """True iff the quoted term mentions variable `name` (quoted names are unique per level)."""
    if isinstance(term, Var):
        return term.name == name
    return any(_mentions(getattr(term, f.name), name) for f in fields(term) if f.name != "param")


class DepTypeChecker:
    def __init__(self) -> None:
        self.eval_steps = 0
        self.conv_checks = 0
        self.infer_calls = 0
        self.check_calls = 0

    def apply_closure(self, clos: Closure, arg: Val) -> Val:
        new_env = dict(clos.env)
        new_env[clos.param] = arg
        return self.eval_term(clos.body, new_env)

    def v_app(self, fn: Val, arg: Val) -> Val:
        self.eval_steps += 1
        if isinstance(fn, VLam):
            return self.apply_closure(fn.clos, arg)
        if isinstance(fn, VNeutral):
            return VNeutral(NApp(fn.neu, arg))
        raise DepTypeError(f"Cannot apply non-function value: {fn}")

    def v_nat_elim(self, motive: Val, base: Val, step: Val, target: Val) -> Val:
        self.eval_steps += 1
        if isinstance(target, VZero):
            return base
        if isinstance(target, VSucc):
            ih = self.v_nat_elim(motive, base, step, target.pred)
            return self.v_app(self.v_app(step, target.pred), ih)
        if isinstance(target, VNeutral):
            return VNeutral(NNatElim(motive, base, step, target.neu))
        raise DepTypeError(f"NatElim target is not a Nat value: {target}")

    def eval_term(self, term: Term, env: Dict[str, Val]) -> Val:
        self.eval_steps += 1
        if isinstance(term, UType):
            return VType()
        if isinstance(term, Var):
            if term.name not in env:
                raise DepTypeError(f"Unbound variable during evaluation: {term.name}")
            return env[term.name]
        if isinstance(term, Pi):
            return VPi(self.eval_term(term.dom, env), Closure(dict(env), term.param, term.cod))
        if isinstance(term, Lam):
            return VLam(Closure(dict(env), term.param, term.body))
        if isinstance(term, App):
            return self.v_app(self.eval_term(term.fn, env), self.eval_term(term.arg, env))
        if isinstance(term, Ann):
            return self.eval_term(term.term, env)
        if isinstance(term, Nat):
            return VNat()
        if isinstance(term, Zero):
            return VZero()
        if isinstance(term, Succ):
            return VSucc(self.eval_term(term.pred, env))
        if isinstance(term, NatElim):
            return self.v_nat_elim(
                self.eval_term(term.motive, env),
                self.eval_term(term.base, env),
                self.eval_term(term.step, env),
                self.eval_term(term.target, env),
            )
        if isinstance(term, Eq):
            return VEq(
                self.eval_term(term.ty, env),
                self.eval_term(term.lhs, env),
                self.eval_term(term.rhs, env),
            )
        if isinstance(term, Refl):
            return VRefl(self.eval_term(term.val, env))
        raise DepTypeError(f"Unknown term: {term}")

    def quote_neutral(self, lvl: int, neu: Neutral) -> Term:
        if isinstance(neu, NVar):
            return Var(f"v{neu.level}")
        if isinstance(neu, NApp):
            return App(self.quote_neutral(lvl, neu.fn), self.quote(lvl, neu.arg))
        return NatElim(
            self.quote(lvl, neu.motive),
            self.quote(lvl, neu.base),
            self.quote(lvl, neu.step),
            self.quote_neutral(lvl, neu.target),
        )

    def quote(self, lvl: int, val: Val) -> Term:
        if isinstance(val, VType):
            return UType()
        if isinstance(val, VNat):
            return Nat()
        if isinstance(val, VZero):
            return Zero()
        if isinstance(val, VSucc):
            return Succ(self.quote(lvl, val.pred))
        if isinstance(val, VPi):
            v_var = VNeutral(NVar(lvl))
            return Pi(f"v{lvl}", self.quote(lvl, val.dom), self.quote(lvl + 1, self.apply_closure(val.cod, v_var)))
        if isinstance(val, VLam):
            name = f"v{lvl}"
            body = self.quote(lvl + 1, self.apply_closure(val.clos, VNeutral(NVar(lvl))))
            # Eta: \v. f v is read back as f when f does not mention v
            if isinstance(body, App) and body.arg == Var(name) and not _mentions(body.fn, name):
                return body.fn
            return Lam(name, body)
        if isinstance(val, VEq):
            return Eq(self.quote(lvl, val.ty), self.quote(lvl, val.lhs), self.quote(lvl, val.rhs))
        if isinstance(val, VRefl):
            return Refl(self.quote(lvl, val.val))
        return self.quote_neutral(lvl, val.neu)

    def conv(self, lvl: int, v1: Val, v2: Val) -> bool:
        """Definitional equality via NbE readback (with eta for functions)."""
        self.conv_checks += 1
        return self.quote(lvl, v1) == self.quote(lvl, v2)

    def check(self, ctx: Dict[str, Val], env: Dict[str, Val], lvl: int, term: Term, expected: Val) -> None:
        self.check_calls += 1
        if isinstance(term, Lam):
            if not isinstance(expected, VPi):
                raise DepTypeError(f"Expected Pi type for lambda, got {expected}")
            v_var = VNeutral(NVar(lvl))
            cod_ty = self.apply_closure(expected.cod, v_var)
            ctx2 = dict(ctx)
            ctx2[term.param] = expected.dom
            env2 = dict(env)
            env2[term.param] = v_var
            self.check(ctx2, env2, lvl + 1, term.body, cod_ty)
            return
        if isinstance(term, Refl):
            if not isinstance(expected, VEq):
                raise DepTypeError(f"Expected Eq type for Refl, got {expected}")
            self.check(ctx, env, lvl, term.val, expected.ty)
            v = self.eval_term(term.val, env)
            if not (self.conv(lvl, v, expected.lhs) and self.conv(lvl, v, expected.rhs)):
                raise DepTypeError(
                    f"Refl definitional equality failed: {self.quote(lvl, expected.lhs)} != {self.quote(lvl, expected.rhs)}"
                )
            return
        inferred = self.infer(ctx, env, lvl, term)
        if not self.conv(lvl, inferred, expected):
            raise DepTypeError(
                f"Type mismatch: inferred {self.quote(lvl, inferred)}, expected {self.quote(lvl, expected)}"
            )

    def infer(self, ctx: Dict[str, Val], env: Dict[str, Val], lvl: int, term: Term) -> Val:
        self.infer_calls += 1
        if isinstance(term, UType):
            return VType()  # Type-in-Type for compact educational core
        if isinstance(term, Nat):
            return VType()
        if isinstance(term, Zero):
            return VNat()
        if isinstance(term, Succ):
            self.check(ctx, env, lvl, term.pred, VNat())
            return VNat()
        if isinstance(term, Var):
            if term.name not in ctx:
                raise DepTypeError(f"Unbound variable: {term.name}")
            return ctx[term.name]
        if isinstance(term, Ann):
            self.check(ctx, env, lvl, term.ty, VType())
            ty_val = self.eval_term(term.ty, env)
            self.check(ctx, env, lvl, term.term, ty_val)
            return ty_val
        if isinstance(term, Pi):
            self.check(ctx, env, lvl, term.dom, VType())
            dom_val = self.eval_term(term.dom, env)
            ctx2 = dict(ctx)
            ctx2[term.param] = dom_val
            env2 = dict(env)
            env2[term.param] = VNeutral(NVar(lvl))
            self.check(ctx2, env2, lvl + 1, term.cod, VType())
            return VType()
        if isinstance(term, App):
            fn_ty = self.infer(ctx, env, lvl, term.fn)
            if not isinstance(fn_ty, VPi):
                raise DepTypeError(f"Cannot apply non-Pi term: {fn_ty}")
            self.check(ctx, env, lvl, term.arg, fn_ty.dom)
            arg_val = self.eval_term(term.arg, env)
            return self.apply_closure(fn_ty.cod, arg_val)
        if isinstance(term, Eq):
            self.check(ctx, env, lvl, term.ty, VType())
            ty_val = self.eval_term(term.ty, env)
            self.check(ctx, env, lvl, term.lhs, ty_val)
            self.check(ctx, env, lvl, term.rhs, ty_val)
            return VType()
        if isinstance(term, NatElim):
            # motive : Nat -> Type
            motive_ty = VPi(VNat(), Closure({}, "_", UType()))
            self.check(ctx, env, lvl, term.motive, motive_ty)
            m_val = self.eval_term(term.motive, env)
            self.check(ctx, env, lvl, term.base, self.v_app(m_val, VZero()))
            # step : Pi (k : Nat). motive k -> motive (Succ k)
            # The motive enters as a value, so its own variables k and ih cannot be captured.
            step_ty = self.eval_term(
                Pi("k", Nat(), Pi("ih", App(Var("motive"), Var("k")), App(Var("motive"), Succ(Var("k"))))),
                {"motive": m_val},
            )
            self.check(ctx, env, lvl, term.step, step_ty)
            self.check(ctx, env, lvl, term.target, VNat())
            t_val = self.eval_term(term.target, env)
            return self.v_app(m_val, t_val)
        raise DepTypeError(f"Cannot infer type for unannotated term: {term}")


def nat_lit(n: int) -> Term:
    t: Term = Zero()
    for _ in range(n):
        t = Succ(t)
    return t


def build_nat_add_term() -> Term:
    """Annotated dependent term `add : Nat -> Nat -> Nat` via NatElim."""
    add_ty = Pi("m", Nat(), Pi("n", Nat(), Nat()))
    add_body = Lam(
        "m",
        Lam(
            "n",
            NatElim(
                motive=Lam("_", Nat()),
                base=Var("n"),
                step=Lam("k", Lam("ih", Succ(Var("ih")))),
                target=Var("m"),
            ),
        ),
    )
    return Ann(add_body, add_ty)


def run_benchmarks() -> Dict[str, object]:
    add_fn = build_nat_add_term()
    ks = [4, 8, 16, 32, 64]
    rows: List[Dict[str, object]] = []

    for k in ks:
        checker = DepTypeChecker()
        # Prove Eq Nat (add k k) (2*k) by Refl (2*k)
        lhs_expr = App(App(add_fn, nat_lit(k)), nat_lit(k))
        rhs_expr = nat_lit(2 * k)
        proof_term = Ann(Refl(rhs_expr), Eq(Nat(), lhs_expr, rhs_expr))
        t0 = time.perf_counter()
        checker.infer({}, {}, 0, proof_term)
        ms = (time.perf_counter() - t0) * 1000.0
        rows.append(
            {
                "k": k,
                "sum_val": 2 * k,
                "eval_steps": checker.eval_steps,
                "infer_calls": checker.infer_calls,
                "check_calls": checker.check_calls,
                "conv_checks": checker.conv_checks,
                "latency_ms": round(ms, 3),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Dependent Type Checking: NbE Normalization Steps for add(k, k) == 2k",
        subtitle="Propositional equality proof `Refl(2k) : Eq Nat (add k k) (2k)` via NatElim",
        x_labels=[f"k={r['k']}" for r in rows],
        series=[
            ("NbE Eval Steps", [float(r["eval_steps"]) for r in rows]),
            ("Check Judgments", [float(r["check_calls"]) for r in rows]),
            ("Infer Judgments", [float(r["infer_calls"]) for r in rows]),
        ],
        y_label="Operations / Judgments",
        out_path=charts_dir / "deptypes_nbe_scaling.svg",
    )

    bar_chart(
        title="Bidirectional Dependent Type-Checking Latency (ms)",
        subtitle="End-to-end inference, NbE evaluation, and definitional conversion checking",
        labels=[f"k={r['k']}" for r in rows],
        values=[float(r["latency_ms"]) for r in rows],
        y_label="Latency (ms)",
        out_path=charts_dir / "deptypes_judgment_breakdown.svg",
    )

    return {"nat_add_proofs": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
