#!/usr/bin/env python3
"""Minimal Dependent Type Theory Kernel Checker (Lean / Calculus of Constructions).

Implements from scratch using only Python's standard library:
1. Core dependent type theory AST with de Bruijn-safe capture-avoiding substitution:
   - Universe hierarchy `Sort(u)` (`Prop = Sort(0)`, `Type 0 = Sort(1)`, ...)
   - Dependent function types `Pi(name, domain, codomain)`
   - Lambda abstractions `Lam(name, domain, body)` and applications `App(fn, arg)`
   - Inductive `Nat` (`Zero`, `Succ`, `NatRec`) and propositional equality (`Eq`, `Refl`, `EqRec`).
2. Weak-Head Normal Form (WHNF) evaluator supporting beta-reduction, iota-reduction
   (recursors on `Zero`, `Succ`, `Refl`), and delta-reduction (global definitions),
   plus structural alpha/definitional conversion checking `is_def_eq`.
3. Small Trusted Kernel (`infer_type` / `check_type`) verifying genuine dependent
   proofs (polymorphic identity, Modus Ponens, Leibniz equality symmetry & transitivity,
   Nat addition `add 3 4 = 7` by `rfl`) and rejecting ill-typed/unsound terms.
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


class TypeErrorKernel(Exception):
    """Raised by the trusted kernel when a proof term fails typechecking."""


# --- Dependent Type Theory Core Term AST ---


class Expr:
    def node_count(self) -> int:
        return 1


@dataclass(frozen=True)
class Sort(Expr):
    level: int  # 0 = Prop, 1 = Type 0, 2 = Type 1


@dataclass(frozen=True)
class Var(Expr):
    name: str


@dataclass(frozen=True)
class Pi(Expr):
    name: str
    dom: Expr
    cod: Expr

    def node_count(self) -> int:
        return 1 + self.dom.node_count() + self.cod.node_count()


@dataclass(frozen=True)
class Lam(Expr):
    name: str
    dom: Expr
    body: Expr

    def node_count(self) -> int:
        return 1 + self.dom.node_count() + self.body.node_count()


@dataclass(frozen=True)
class App(Expr):
    fn: Expr
    arg: Expr

    def node_count(self) -> int:
        return 1 + self.fn.node_count() + self.arg.node_count()


@dataclass(frozen=True)
class NatT(Expr):
    tag: str = "Nat"


@dataclass(frozen=True)
class Zero(Expr):
    tag: str = "Zero"


@dataclass(frozen=True)
class Succ(Expr):
    n: Expr

    def node_count(self) -> int:
        return 1 + self.n.node_count()


@dataclass(frozen=True)
class NatRec(Expr):
    """Nat.rec motive z_case s_case target."""

    motive: Expr  # Nat -> Sort u
    z_case: Expr  # motive 0
    s_case: Expr  # Pi n:Nat, motive n -> motive (Succ n)
    target: Expr  # Nat

    def node_count(self) -> int:
        return 1 + self.motive.node_count() + self.z_case.node_count() + self.s_case.node_count() + self.target.node_count()


@dataclass(frozen=True)
class EqT(Expr):
    ty: Expr
    lhs: Expr
    rhs: Expr

    def node_count(self) -> int:
        return 1 + self.ty.node_count() + self.lhs.node_count() + self.rhs.node_count()


@dataclass(frozen=True)
class Refl(Expr):
    ty: Expr
    val: Expr

    def node_count(self) -> int:
        return 1 + self.ty.node_count() + self.val.node_count()


@dataclass(frozen=True)
class EqRec(Expr):
    """Eq.rec A a motive base b proof."""

    ty: Expr
    lhs: Expr
    motive: Expr  # A -> Sort u
    base: Expr    # motive lhs
    rhs: Expr
    proof: Expr   # Eq A lhs rhs

    def node_count(self) -> int:
        return (
            1
            + self.ty.node_count()
            + self.lhs.node_count()
            + self.motive.node_count()
            + self.base.node_count()
            + self.rhs.node_count()
            + self.proof.node_count()
        )


# --- Capture-Avoiding Substitution & WHNF Reduction ---

_FRESH_COUNTER = 0


def _fresh(base: str) -> str:
    global _FRESH_COUNTER
    _FRESH_COUNTER += 1
    return f"{base}${_FRESH_COUNTER}"


def free_vars(e: Expr) -> set[str]:
    if isinstance(e, Var):
        return {e.name}
    if isinstance(e, (Sort, NatT, Zero)):
        return set()
    if isinstance(e, (Pi, Lam)):
        body = e.cod if isinstance(e, Pi) else e.body
        return free_vars(e.dom) | (free_vars(body) - {e.name})
    if isinstance(e, App):
        return free_vars(e.fn) | free_vars(e.arg)
    if isinstance(e, Succ):
        return free_vars(e.n)
    if isinstance(e, NatRec):
        return free_vars(e.motive) | free_vars(e.z_case) | free_vars(e.s_case) | free_vars(e.target)
    if isinstance(e, EqT):
        return free_vars(e.ty) | free_vars(e.lhs) | free_vars(e.rhs)
    if isinstance(e, Refl):
        return free_vars(e.ty) | free_vars(e.val)
    if isinstance(e, EqRec):
        return (
            free_vars(e.ty)
            | free_vars(e.lhs)
            | free_vars(e.motive)
            | free_vars(e.base)
            | free_vars(e.rhs)
            | free_vars(e.proof)
        )
    raise TypeErrorKernel(f"Unknown expr: {e}")


def subst(e: Expr, var: str, val: Expr) -> Expr:
    if isinstance(e, Var):
        return val if e.name == var else e
    if isinstance(e, (Sort, NatT, Zero)):
        return e
    if isinstance(e, Pi):
        new_dom = subst(e.dom, var, val)
        if e.name == var:
            return Pi(e.name, new_dom, e.cod)
        if e.name in free_vars(val):
            nf = _fresh(e.name)
            renamed = subst(e.cod, e.name, Var(nf))
            return Pi(nf, new_dom, subst(renamed, var, val))
        return Pi(e.name, new_dom, subst(e.cod, var, val))
    if isinstance(e, Lam):
        new_dom = subst(e.dom, var, val)
        if e.name == var:
            return Lam(e.name, new_dom, e.body)
        if e.name in free_vars(val):
            nf = _fresh(e.name)
            renamed = subst(e.body, e.name, Var(nf))
            return Lam(nf, new_dom, subst(renamed, var, val))
        return Lam(e.name, new_dom, subst(e.body, var, val))
    if isinstance(e, App):
        return App(subst(e.fn, var, val), subst(e.arg, var, val))
    if isinstance(e, Succ):
        return Succ(subst(e.n, var, val))
    if isinstance(e, NatRec):
        return NatRec(
            subst(e.motive, var, val),
            subst(e.z_case, var, val),
            subst(e.s_case, var, val),
            subst(e.target, var, val),
        )
    if isinstance(e, EqT):
        return EqT(subst(e.ty, var, val), subst(e.lhs, var, val), subst(e.rhs, var, val))
    if isinstance(e, Refl):
        return Refl(subst(e.ty, var, val), subst(e.val, var, val))
    if isinstance(e, EqRec):
        return EqRec(
            subst(e.ty, var, val),
            subst(e.lhs, var, val),
            subst(e.motive, var, val),
            subst(e.base, var, val),
            subst(e.rhs, var, val),
            subst(e.proof, var, val),
        )
    raise TypeErrorKernel(f"Unknown expr: {e}")


class Kernel:
    """Minimal trusted dependent typechecker with WHNF reduction."""

    def __init__(self) -> None:
        self.defs: Dict[str, Tuple[Expr, Expr]] = {}  # name -> (type, value)
        self.reduction_steps = 0

    def define(self, name: str, expected_ty: Expr, val: Expr) -> None:
        if name in self.defs:
            # Earlier theorems mention the old value by name, so it must never change
            raise TypeErrorKernel(f"{name} is already defined")
        self.infer_sort(expected_ty, {})
        inferred = self.infer(val, {})
        if not self.is_def_eq(inferred, expected_ty):
            raise TypeErrorKernel(f"Definition {name} type mismatch: got {inferred}, expected {expected_ty}")
        self.defs[name] = (expected_ty, val)

    def whnf(self, e: Expr) -> Expr:
        while True:
            if isinstance(e, Var) and e.name in self.defs:
                self.reduction_steps += 1
                e = self.defs[e.name][1]
                continue
            if isinstance(e, App):
                fn = self.whnf(e.fn)
                if isinstance(fn, Lam):
                    self.reduction_steps += 1
                    e = subst(fn.body, fn.name, e.arg)
                    continue
                return App(fn, e.arg)
            if isinstance(e, NatRec):
                tgt = self.whnf(e.target)
                if isinstance(tgt, Zero):
                    self.reduction_steps += 1
                    e = e.z_case
                    continue
                if isinstance(tgt, Succ):
                    self.reduction_steps += 1
                    rec_call = NatRec(e.motive, e.z_case, e.s_case, tgt.n)
                    e = App(App(e.s_case, tgt.n), rec_call)
                    continue
                return NatRec(e.motive, e.z_case, e.s_case, tgt)
            if isinstance(e, EqRec):
                pf = self.whnf(e.proof)
                if isinstance(pf, Refl):
                    self.reduction_steps += 1
                    e = e.base
                    continue
                return EqRec(e.ty, e.lhs, e.motive, e.base, e.rhs, pf)
            return e

    def is_def_eq(self, a: Expr, b: Expr) -> bool:
        a = self.whnf(a)
        b = self.whnf(b)
        if type(a) is not type(b):
            return False
        if isinstance(a, Sort) and isinstance(b, Sort):
            return a.level == b.level
        if isinstance(a, Var) and isinstance(b, Var):
            return a.name == b.name
        if isinstance(a, (NatT, Zero)):
            return True
        if isinstance(a, Succ) and isinstance(b, Succ):
            return self.is_def_eq(a.n, b.n)
        if isinstance(a, App) and isinstance(b, App):
            return self.is_def_eq(a.fn, b.fn) and self.is_def_eq(a.arg, b.arg)
        if isinstance(a, Pi) and isinstance(b, Pi):
            if not self.is_def_eq(a.dom, b.dom):
                return False
            nf = _fresh("eq")
            return self.is_def_eq(subst(a.cod, a.name, Var(nf)), subst(b.cod, b.name, Var(nf)))
        if isinstance(a, Lam) and isinstance(b, Lam):
            if not self.is_def_eq(a.dom, b.dom):
                return False
            nf = _fresh("eq")
            return self.is_def_eq(subst(a.body, a.name, Var(nf)), subst(b.body, b.name, Var(nf)))
        if isinstance(a, EqT) and isinstance(b, EqT):
            return self.is_def_eq(a.ty, b.ty) and self.is_def_eq(a.lhs, b.lhs) and self.is_def_eq(a.rhs, b.rhs)
        if isinstance(a, Refl) and isinstance(b, Refl):
            return self.is_def_eq(a.ty, b.ty) and self.is_def_eq(a.val, b.val)
        if isinstance(a, NatRec) and isinstance(b, NatRec):
            return (
                self.is_def_eq(a.motive, b.motive)
                and self.is_def_eq(a.z_case, b.z_case)
                and self.is_def_eq(a.s_case, b.s_case)
                and self.is_def_eq(a.target, b.target)
            )
        if isinstance(a, EqRec) and isinstance(b, EqRec):
            return (
                self.is_def_eq(a.ty, b.ty)
                and self.is_def_eq(a.lhs, b.lhs)
                and self.is_def_eq(a.motive, b.motive)
                and self.is_def_eq(a.base, b.base)
                and self.is_def_eq(a.rhs, b.rhs)
                and self.is_def_eq(a.proof, b.proof)
            )
        return False

    def _open_binder(self, name: str, body: Expr, ctx: Dict[str, Expr]) -> Tuple[str, Expr]:
        """Rename a binder that would shadow a local variable or a global definition.

        Types in `ctx` mention variables by name and `whnf` unfolds definitions by name,
        so a reused name would silently change what those occurrences refer to.
        """
        if name not in ctx and name not in self.defs:
            return name, body
        nf = _fresh(name)
        return nf, subst(body, name, Var(nf))

    def _check_motive(self, motive: Expr, dom: Expr, ctx: Dict[str, Expr], what: str) -> None:
        """Require `motive : dom -> Sort u`."""
        mot_ty = self.whnf(self.infer(motive, ctx))
        if not (isinstance(mot_ty, Pi) and self.is_def_eq(mot_ty.dom, dom)):
            raise TypeErrorKernel(f"{what} motive must be a family of types over its index")
        _, cod = self._open_binder(mot_ty.name, mot_ty.cod, ctx)
        if not isinstance(self.whnf(cod), Sort):
            raise TypeErrorKernel(f"{what} motive must return types (a Sort)")

    def infer_sort(self, e: Expr, ctx: Dict[str, Expr]) -> int:
        ty = self.whnf(self.infer(e, ctx))
        if not isinstance(ty, Sort):
            raise TypeErrorKernel(f"Expected a Sort (Prop/Type), got {ty}")
        return ty.level

    def infer(self, e: Expr, ctx: Dict[str, Expr]) -> Expr:
        if isinstance(e, Sort):
            return Sort(e.level + 1)
        if isinstance(e, Var):
            if e.name in ctx:
                return ctx[e.name]
            if e.name in self.defs:
                return self.defs[e.name][0]
            raise TypeErrorKernel(f"Unbound variable: {e.name}")
        if isinstance(e, Pi):
            u1 = self.infer_sort(e.dom, ctx)
            name, cod = self._open_binder(e.name, e.cod, ctx)
            ctx2 = dict(ctx)
            ctx2[name] = e.dom
            u2 = self.infer_sort(cod, ctx2)
            # Impredicative Prop rule: if codomain lives in Prop (0), Pi lives in Prop (0)
            return Sort(0 if u2 == 0 else max(u1, u2))
        if isinstance(e, Lam):
            self.infer_sort(e.dom, ctx)
            name, body = self._open_binder(e.name, e.body, ctx)
            ctx2 = dict(ctx)
            ctx2[name] = e.dom
            body_ty = self.infer(body, ctx2)
            return Pi(name, e.dom, body_ty)
        if isinstance(e, App):
            fn_ty = self.whnf(self.infer(e.fn, ctx))
            if not isinstance(fn_ty, Pi):
                raise TypeErrorKernel(f"Cannot apply non-function of type {fn_ty}")
            arg_ty = self.infer(e.arg, ctx)
            if not self.is_def_eq(arg_ty, fn_ty.dom):
                raise TypeErrorKernel(f"Argument type mismatch: got {arg_ty}, expected {fn_ty.dom}")
            return subst(fn_ty.cod, fn_ty.name, e.arg)
        if isinstance(e, NatT):
            return Sort(1)
        if isinstance(e, Zero):
            return NatT()
        if isinstance(e, Succ):
            if not self.is_def_eq(self.infer(e.n, ctx), NatT()):
                raise TypeErrorKernel("Succ expects Nat")
            return NatT()
        if isinstance(e, NatRec):
            self._check_motive(e.motive, NatT(), ctx, "NatRec")
            z_ty = self.infer(e.z_case, ctx)
            if not self.is_def_eq(z_ty, App(e.motive, Zero())):
                raise TypeErrorKernel("NatRec zero case type mismatch")
            n, ih = _fresh("n"), _fresh("ih")  # must not capture free variables of the motive
            s_expected = Pi(n, NatT(), Pi(ih, App(e.motive, Var(n)), App(e.motive, Succ(Var(n)))))
            if not self.is_def_eq(self.infer(e.s_case, ctx), s_expected):
                raise TypeErrorKernel("NatRec succ case type mismatch")
            if not self.is_def_eq(self.infer(e.target, ctx), NatT()):
                raise TypeErrorKernel("NatRec target must be Nat")
            return App(e.motive, e.target)
        if isinstance(e, EqT):
            self.infer_sort(e.ty, ctx)
            if not self.is_def_eq(self.infer(e.lhs, ctx), e.ty):
                raise TypeErrorKernel("Eq lhs type mismatch")
            if not self.is_def_eq(self.infer(e.rhs, ctx), e.ty):
                raise TypeErrorKernel("Eq rhs type mismatch")
            return Sort(0)  # Prop
        if isinstance(e, Refl):
            self.infer_sort(e.ty, ctx)
            if not self.is_def_eq(self.infer(e.val, ctx), e.ty):
                raise TypeErrorKernel("Refl value type mismatch")
            return EqT(e.ty, e.val, e.val)
        if isinstance(e, EqRec):
            self.infer_sort(e.ty, ctx)
            if not self.is_def_eq(self.infer(e.lhs, ctx), e.ty):
                raise TypeErrorKernel("EqRec lhs mismatch")
            if not self.is_def_eq(self.infer(e.rhs, ctx), e.ty):
                raise TypeErrorKernel("EqRec rhs mismatch")
            self._check_motive(e.motive, e.ty, ctx, "EqRec")
            if not self.is_def_eq(self.infer(e.base, ctx), App(e.motive, e.lhs)):
                raise TypeErrorKernel("EqRec base mismatch")
            if not self.is_def_eq(self.infer(e.proof, ctx), EqT(e.ty, e.lhs, e.rhs)):
                raise TypeErrorKernel("EqRec proof mismatch")
            return App(e.motive, e.rhs)
        raise TypeErrorKernel(f"Unsupported term: {e}")


def nat_lit(n: int) -> Expr:
    cur: Expr = Zero()
    for _ in range(n):
        cur = Succ(cur)
    return cur


def build_standard_theorems() -> Tuple[Kernel, List[Dict[str, object]]]:
    k = Kernel()
    results: List[Dict[str, object]] = []

    def check_thm(name: str, ty: Expr, proof: Expr) -> None:
        steps_before = k.reduction_steps
        t0 = time.perf_counter()
        k.define(name, ty, proof)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        results.append(
            {
                "theorem": name,
                "ast_nodes": ty.node_count() + proof.node_count(),
                "reduction_steps": k.reduction_steps - steps_before,
                "check_ms": round(dt_ms, 3),
                "verified": True,
            }
        )

    # 1. Polymorphic Identity: Pi (A : Type 0), A -> A
    id_ty = Pi("A", Sort(1), Pi("x", Var("A"), Var("A")))
    id_pf = Lam("A", Sort(1), Lam("x", Var("A"), Var("x")))
    check_thm("poly_id", id_ty, id_pf)

    # 2. Modus Ponens in Prop: Pi (P Q : Prop), P -> (P -> Q) -> Q
    mp_ty = Pi("P", Sort(0), Pi("Q", Sort(0), Pi("hp", Var("P"), Pi("hpq", Pi("_", Var("P"), Var("Q")), Var("Q")))))
    mp_pf = Lam("P", Sort(0), Lam("Q", Sort(0), Lam("hp", Var("P"), Lam("hpq", Pi("_", Var("P"), Var("Q")), App(Var("hpq"), Var("hp"))))))
    check_thm("modus_ponens", mp_ty, mp_pf)

    # 3. Leibniz Equality Symmetry: Pi (A : Type 0) (x y : A), Eq A x y -> Eq A y x
    symm_ty = Pi("A", Sort(1), Pi("x", Var("A"), Pi("y", Var("A"), Pi("h", EqT(Var("A"), Var("x"), Var("y")), EqT(Var("A"), Var("y"), Var("x"))))))
    symm_pf = Lam(
        "A", Sort(1),
        Lam(
            "x", Var("A"),
            Lam(
                "y", Var("A"),
                Lam(
                    "h", EqT(Var("A"), Var("x"), Var("y")),
                    EqRec(
                        Var("A"),
                        Var("x"),
                        Lam("z", Var("A"), EqT(Var("A"), Var("z"), Var("x"))),
                        Refl(Var("A"), Var("x")),
                        Var("y"),
                        Var("h"),
                    ),
                ),
            ),
        ),
    )
    check_thm("eq_symm", symm_ty, symm_pf)

    # 4. Leibniz Equality Transitivity: Eq x y -> Eq y z -> Eq x z
    trans_ty = Pi(
        "A", Sort(1),
        Pi("x", Var("A"), Pi("y", Var("A"), Pi("z", Var("A"),
            Pi("h1", EqT(Var("A"), Var("x"), Var("y")),
                Pi("h2", EqT(Var("A"), Var("y"), Var("z")), EqT(Var("A"), Var("x"), Var("z"))))))),
    )
    trans_pf = Lam(
        "A", Sort(1),
        Lam("x", Var("A"), Lam("y", Var("A"), Lam("z", Var("A"),
            Lam("h1", EqT(Var("A"), Var("x"), Var("y")),
                Lam("h2", EqT(Var("A"), Var("y"), Var("z")),
                    EqRec(
                        Var("A"), Var("y"),
                        Lam("w", Var("A"), EqT(Var("A"), Var("x"), Var("w"))),
                        Var("h1"),
                        Var("z"),
                        Var("h2"),
                    )))))),
    )
    check_thm("eq_trans", trans_ty, trans_pf)

    # 5. Nat addition via NatRec + computational proofs by rfl, such as add 3 4 = 7
    add_ty = Pi("a", NatT(), Pi("b", NatT(), NatT()))
    add_def = Lam(
        "a", NatT(),
        Lam(
            "b", NatT(),
            NatRec(
                Lam("_", NatT(), NatT()),
                Var("b"),
                Lam("_", NatT(), Lam("ih", NatT(), Succ(Var("ih")))),
                Var("a"),
            ),
        ),
    )
    check_thm("nat_add", add_ty, add_def)

    for a_val, b_val in ((3, 4), (8, 9), (15, 16)):
        eq_stmt = EqT(NatT(), App(App(Var("nat_add"), nat_lit(a_val)), nat_lit(b_val)), nat_lit(a_val + b_val))
        check_thm(f"add_{a_val}_{b_val}_rfl", eq_stmt, Refl(NatT(), nat_lit(a_val + b_val)))

    return k, results


def run_benchmarks() -> Dict[str, object]:
    kernel, rows = build_standard_theorems()

    # Soundness check: verify that unsound proof `Eq Nat 2 3` by `Refl 2` is rejected
    unsound_rejected = False
    try:
        kernel.define("bogus_2_eq_3", EqT(NatT(), nat_lit(2), nat_lit(3)), Refl(NatT(), nat_lit(2)))
    except TypeErrorKernel:
        unsound_rejected = True
    assert unsound_rejected

    charts_dir = Path(__file__).parent / "charts"
    bar_chart(
        title="Dependent Type Kernel Verification Latency by Theorem",
        subtitle="Small trusted kernel checking CoC + Nat/Eq recursors with WHNF reduction",
        labels=[str(r["theorem"]) for r in rows],
        values=[float(r["check_ms"]) for r in rows],
        y_label="Check Time (ms)",
        out_path=charts_dir / "kernel_check_latency.svg",
    )

    line_chart(
        title="WHNF Reduction Steps vs. Computational Proof Complexity",
        subtitle="Definitional equality checks (beta + iota + delta reductions) per theorem",
        x_labels=[str(r["theorem"]) for r in rows],
        series=[
            ("Reduction Steps", [float(r["reduction_steps"]) for r in rows]),
            ("AST Nodes", [float(r["ast_nodes"]) for r in rows]),
        ],
        y_label="Count",
        out_path=charts_dir / "kernel_reductions_vs_ast.svg",
    )

    return {"theorems": rows, "unsound_proof_rejected": unsound_rejected}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
