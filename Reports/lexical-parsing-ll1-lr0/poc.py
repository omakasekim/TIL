#!/usr/bin/env python3
"""Compilers Front-End: Deterministic Lexer, LL(1) Table Parser & LR(0) Canonical Automaton.

Implements:
1. Maximal-munch deterministic arithmetic lexer (NUM, ID, +, *, (, ), $).
2. Automatic FIRST/FOLLOW set computation and LL(1) predictive parsing table construction
   for non-left-recursive expression grammar, with stack-driven parse + AST evaluation.
3. LR(0) item-set CLOSURE, GOTO, and canonical collection builder with shift-reduce parsing
   on a conflict-free bracketed expression grammar.
Benchmarks LL(1) vs. LR(0) parse throughput across expression depths.
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

EPS = "EPS"
EOF = "$"


@dataclass(frozen=True)
class Token:
    kind: str
    lexeme: str


def tokenize(src: str) -> List[Token]:
    tokens: List[Token] = []
    i = 0
    n = len(src)
    while i < n:
        ch = src[i]
        if ch.isspace():
            i += 1
        elif ch.isdecimal():
            j = i
            while j < n and src[j].isdecimal():
                j += 1
            tokens.append(Token("num", src[i:j]))
            i = j
        elif ch.isalpha() or ch == "_":
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            tokens.append(Token("id", src[i:j]))
            i = j
        elif ch in "+*()":
            tokens.append(Token(ch, ch))
            i += 1
        else:
            raise ValueError(f"Unexpected char {ch!r} at {i}")
    tokens.append(Token(EOF, EOF))
    return tokens


# ---------------------------------------------------------------------------
# 1. LL(1) Grammar, FIRST/FOLLOW Sets, and Table-Driven Predictive Parser
# ---------------------------------------------------------------------------

LL1_GRAMMAR: Dict[str, List[Tuple[str, ...]]] = {
    "E": [("T", "E'")],
    "E'": [("+", "T", "E'"), (EPS,)],
    "T": [("F", "T'")],
    "T'": [("*", "F", "T'"), (EPS,)],
    "F": [("(", "E", ")"), ("num",)],
}


def compute_first_follow(grammar: Dict[str, List[Tuple[str, ...]]], start: str) -> Tuple[Dict[str, Set[str]], Dict[str, Set[str]]]:
    nonterms = set(grammar.keys())
    first: Dict[str, Set[str]] = {nt: set() for nt in nonterms}
    follow: Dict[str, Set[str]] = {nt: set() for nt in nonterms}
    follow[start].add(EOF)

    def first_of_seq(seq: Tuple[str, ...]) -> Set[str]:
        res: Set[str] = set()
        for sym in seq:
            if sym == EPS:
                res.add(EPS)
                return res
            if sym not in nonterms:
                res.add(sym)
                return res
            res |= first[sym] - {EPS}
            if EPS not in first[sym]:
                return res
        res.add(EPS)
        return res

    changed = True
    while changed:
        changed = False
        for lhs, prods in grammar.items():
            for rhs in prods:
                f = first_of_seq(rhs)
                if not f.issubset(first[lhs]):
                    first[lhs] |= f
                    changed = True

    changed = True
    while changed:
        changed = False
        for lhs, prods in grammar.items():
            for rhs in prods:
                for i, sym in enumerate(rhs):
                    if sym in nonterms:
                        beta = rhs[i + 1 :]
                        fb = first_of_seq(beta) if beta else {EPS}
                        add_set = fb - {EPS}
                        if EPS in fb:
                            add_set |= follow[lhs]
                        if not add_set.issubset(follow[sym]):
                            follow[sym] |= add_set
                            changed = True

    return first, follow


def build_ll1_table(grammar: Dict[str, List[Tuple[str, ...]]], start: str) -> Dict[Tuple[str, str], Tuple[str, ...]]:
    first, follow = compute_first_follow(grammar, start)
    nonterms = set(grammar.keys())
    table: Dict[Tuple[str, str], Tuple[str, ...]] = {}

    def add_entry(lhs: str, terminal: str, rhs: Tuple[str, ...]) -> None:
        other = table.setdefault((lhs, terminal), rhs)
        if other != rhs:
            raise ValueError(f"Grammar is not LL(1): {lhs} on {terminal!r} can be {other} or {rhs}")


    for lhs, prods in grammar.items():
        for rhs in prods:
            rhs_first: Set[str] = set()
            nullable = True
            for sym in rhs:
                if sym == EPS:
                    break
                if sym not in nonterms:
                    rhs_first.add(sym)
                    nullable = False
                    break
                rhs_first |= first[sym] - {EPS}
                if EPS not in first[sym]:
                    nullable = False
                    break
            for t in rhs_first:
                add_entry(lhs, t, rhs)
            if nullable:
                for t in follow[lhs]:
                    add_entry(lhs, t, rhs)
    return table


def parse_ll1(tokens: List[Token], table: Dict[Tuple[str, str], Tuple[str, ...]], start: str = "E") -> int:
    """Table-driven LL(1) parser returning total derivations applied."""
    stack: List[str] = [EOF, start]
    pos = 0
    steps = 0
    while stack:
        top = stack.pop()
        cur = tokens[pos].kind
        if top == cur:
            pos += 1
        elif (top, cur) in table:
            rhs = table[(top, cur)]
            steps += 1
            if rhs != (EPS,):
                for sym in reversed(rhs):
                    stack.append(sym)
        else:
            raise SyntaxError(f"LL(1) syntax error: top={top}, lookahead={cur}")
    return steps


@dataclass
class ParseNode:
    symbol: str
    lexeme: str = ""
    children: List[ParseNode] = field(default_factory=list)


def parse_tree_ll1(tokens: List[Token], table: Dict[Tuple[str, str], Tuple[str, ...]], start: str = "E") -> ParseNode:
    """Same predictive parse as `parse_ll1`, keeping the derivation as a tree."""
    root = ParseNode(start)
    stack: List[ParseNode] = [ParseNode(EOF), root]
    pos = 0
    while stack:
        node = stack.pop()
        cur = tokens[pos]
        if node.symbol == cur.kind:
            node.lexeme = cur.lexeme
            pos += 1
        elif (node.symbol, cur.kind) in table:
            rhs = table[(node.symbol, cur.kind)]
            node.children = [ParseNode(sym) for sym in rhs if sym != EPS]
            stack.extend(reversed(node.children))
        else:
            raise SyntaxError(f"LL(1) syntax error: top={node.symbol}, lookahead={cur.kind}")
    return root


def evaluate(node: ParseNode) -> int:
    """Evaluate a tree of LL1_GRAMMAR. The E' and T' tails are folded from left to right."""
    if node.symbol == "num":
        return int(node.lexeme)
    if node.symbol == "F":
        return evaluate(node.children[1] if node.children[0].symbol == "(" else node.children[0])
    first, tail = node.children
    acc = evaluate(first)
    while tail.children:
        op, operand, tail = tail.children
        acc = acc + evaluate(operand) if op.symbol == "+" else acc * evaluate(operand)
    return acc


# ---------------------------------------------------------------------------
# 2. LR(0) Canonical Collection (CLOSURE / GOTO) & Shift-Reduce Parser
# ---------------------------------------------------------------------------

LR0_PRODS: List[Tuple[str, Tuple[str, ...]]] = [
    ("S'", ("E",)),
    ("E", ("(", "E", "+", "E", ")")),
    ("E", ("(", "E", "*", "E", ")")),
    ("E", ("num",)),
]

Item = Tuple[int, int]  # (prod_index, dot_pos)


def lr0_closure(items: FrozenSet[Item]) -> FrozenSet[Item]:
    nonterms = {lhs for lhs, _ in LR0_PRODS}
    closure: Set[Item] = set(items)
    changed = True
    while changed:
        changed = False
        for p_idx, dot in list(closure):
            _, rhs = LR0_PRODS[p_idx]
            if dot < len(rhs) and rhs[dot] in nonterms:
                nt = rhs[dot]
                for idx, (lhs, _) in enumerate(LR0_PRODS):
                    if lhs == nt and (idx, 0) not in closure:
                        closure.add((idx, 0))
                        changed = True
    return frozenset(closure)


def lr0_goto(items: FrozenSet[Item], sym: str) -> FrozenSet[Item]:
    moved: Set[Item] = set()
    for p_idx, dot in items:
        _, rhs = LR0_PRODS[p_idx]
        if dot < len(rhs) and rhs[dot] == sym:
            moved.add((p_idx, dot + 1))
    return lr0_closure(frozenset(moved)) if moved else frozenset()


def build_lr0_automaton() -> Tuple[List[FrozenSet[Item]], Dict[Tuple[int, str], Tuple[str, int]]]:
    start_state = lr0_closure(frozenset({(0, 0)}))
    states: List[FrozenSet[Item]] = [start_state]
    state_ids: Dict[FrozenSet[Item], int] = {start_state: 0}
    action_goto: Dict[Tuple[int, str], Tuple[str, int]] = {}
    symbols = {"E", "(", ")", "+", "*", "num"}
    terminals = {"(", ")", "+", "*", "num", EOF}

    queue = [0]
    while queue:
        sid = queue.pop(0)
        st = states[sid]
        for sym in sorted(symbols):
            nxt = lr0_goto(st, sym)
            if not nxt:
                continue
            if nxt not in state_ids:
                state_ids[nxt] = len(states)
                states.append(nxt)
                queue.append(state_ids[nxt])
            tgt = state_ids[nxt]
            action_goto[(sid, sym)] = ("shift" if sym in terminals else "goto", tgt)
        for p_idx, dot in st:
            _, rhs = LR0_PRODS[p_idx]
            if dot == len(rhs):
                if p_idx == 0:
                    action_goto[(sid, EOF)] = ("accept", 0)
                else:
                    for t in terminals:
                        action_goto[(sid, t)] = ("reduce", p_idx)
    return states, action_goto


def parse_lr0(tokens: List[Token], table: Dict[Tuple[int, str], Tuple[str, int]]) -> int:
    """Shift-reduce LR(0) parser returning total shift+reduce actions."""
    stack: List[int] = [0]
    pos = 0
    actions = 0
    while True:
        state = stack[-1]
        lookahead = tokens[pos].kind
        act = table.get((state, lookahead))
        if act is None:
            raise SyntaxError(f"LR(0) error at state {state}, token {lookahead}")
        kind, val = act
        actions += 1
        if kind == "shift":
            stack.append(val)
            pos += 1
        elif kind == "reduce":
            lhs, rhs = LR0_PRODS[val]
            for _ in rhs:
                stack.pop()
            _, nxt = table[(stack[-1], lhs)]
            stack.append(nxt)
        elif kind == "accept":
            return actions


def _make_expr(depth: int) -> str:
    if depth <= 0:
        return "42"
    op = "+" if depth % 2 == 0 else "*"
    return f"({_make_expr(depth - 1)} {op} {_make_expr(depth - 1)})"


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    ll1_table = build_ll1_table(LL1_GRAMMAR, "E")
    lr0_states, lr0_table = build_lr0_automaton()

    depths = [4, 6, 8, 10]
    tok_counts: List[int] = []
    ll1_ms: List[float] = []
    lr0_ms: List[float] = []

    for d in depths:
        expr = _make_expr(d)
        toks = tokenize(expr)
        tok_counts.append(len(toks))

        t0 = time.perf_counter()
        for _ in range(5):
            parse_ll1(toks, ll1_table)
        ll1_ms.append(round((time.perf_counter() - t0) / 5.0 * 1000.0, 3))

        t1 = time.perf_counter()
        for _ in range(5):
            parse_lr0(toks, lr0_table)
        lr0_ms.append(round((time.perf_counter() - t1) / 5.0 * 1000.0, 3))

    line_chart(
        title="O(N) Parse Time Scaling: LL(1) Predictive vs. LR(0) Shift-Reduce",
        subtitle="Both table-driven parsers scale linearly with token stream length",
        x_labels=[f"{c} toks" for c in tok_counts],
        series=[("LL(1) Predictive (ms)", ll1_ms), ("LR(0) Shift-Reduce (ms)", lr0_ms)],
        y_label="Parse Time (ms)",
        out_path=out_dir / "parser_scaling_ll1_vs_lr0.svg",
    )

    bar_chart(
        title="Parser Table Footprint: LL(1) Entries vs. LR(0) States & Action Entries",
        subtitle="Comparing static grammar table sizes generated from FIRST/FOLLOW and CLOSURE/GOTO",
        labels=["LL(1) Table Entries", "LR(0) Automaton States", "LR(0) Action/Goto Entries"],
        values=[float(len(ll1_table)), float(len(lr0_states)), float(len(lr0_table))],
        y_label="Count",
        out_path=out_dir / "parser_table_sizes.svg",
        colors=["#38bdf8", "#34d399", "#f59e0b"],
    )

    return {
        "ll1_table_entries": len(ll1_table),
        "lr0_states": len(lr0_states),
        "lr0_table_entries": len(lr0_table),
        "token_counts": tok_counts,
        "ll1_ms": ll1_ms,
        "lr0_ms": lr0_ms,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
