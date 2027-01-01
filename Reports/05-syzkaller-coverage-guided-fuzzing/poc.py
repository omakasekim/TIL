#!/usr/bin/env python3
"""PoC: Coverage-Guided Kernel Syscall Fuzzer (mini-syzkaller + KCOV + KASAN).

Models an ext4-like inline_data + xattr + fallocate kernel subsystem with:
1. KCOV-style edge-coverage bitmap tracking state transitions.
2. KASAN-style shadow-memory bounds checker detecting negative/OOB memmove lengths
   (modeling `ext4_xattr_set_entry` integer underflow -> memmove size -16).
3. Side-by-side benchmark: Blind Random Fuzzer vs. Coverage-Guided Corpus Fuzzer
   measuring edge coverage growth and executions-to-bug.
4. `syz-prog2c`-style standalone C reproducer emitter for discovered crashes.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


class KasanViolation(Exception):
    def __init__(self, func: str, size: int, detail: str) -> None:
        super().__init__(f"KASAN: out-of-bounds Read in {func} (size={size}): {detail}")
        self.func = func
        self.size = size
        self.detail = detail


@dataclass(frozen=True)
class SyscallOp:
    name: str  # "create", "setxattr", "write_inline", "corrupt_ibody", "fallocate"
    arg1: int = 0
    arg2: int = 0


@dataclass
class MiniExt4Inode:
    """Miniature ext4 inode state machine with inline_data & xattr ibody."""

    created: bool = False
    inline_data_len: int = 0
    xattr_count: int = 0
    ibody_header_corrupt: bool = False
    ibody_size: int = 64
    edges: Set[str] = field(default_factory=set)

    def _cov(self, edge: str) -> None:
        self.edges.add(edge)

    def _kasan_memmove(self, src_size: int, func: str) -> None:
        if src_size < 0 or src_size > self.ibody_size:
            raise KasanViolation(func, src_size, f"invalid memmove size {src_size} on ibody({self.ibody_size})")

    def execute(self, op: SyscallOp) -> None:
        if op.name == "create":
            self.created = True
            self._cov("e1:create")
        elif op.name == "write_inline":
            if not self.created:
                self._cov("e2:write_no_inode")
                return
            if 1 <= op.arg1 <= 60:
                self.inline_data_len = op.arg1
                self._cov("e3:inline_written")
            else:
                self._cov("e4:write_non_inline")
        elif op.name == "setxattr":
            if not self.created or self.inline_data_len == 0:
                self._cov("e5:setxattr_skip")
                return
            self.xattr_count += 1
            self._cov("e6:xattr_added")
        elif op.name == "corrupt_ibody":
            if self.created and self.xattr_count >= 1 and op.arg1 == 7:
                self.ibody_header_corrupt = True
                self._cov("e7:ibody_corrupted")
            else:
                self._cov("e8:corrupt_miss")
        elif op.name == "fallocate":
            if not self.created or self.inline_data_len == 0:
                self._cov("e9:fallocate_noop")
                return
            self._cov("e10:convert_inline_data_nolock")
            if self.xattr_count >= 1:
                self._cov("e11:ext4_xattr_ibody_set")
                if self.ibody_header_corrupt and op.arg2 >= 0x1000:
                    # Exact integer underflow bug model: computed copy length becomes -16
                    self._cov("e12:ext4_xattr_set_entry_underflow")
                    remaining = 48 - self.ibody_size  # -16
                    self._kasan_memmove(remaining, "ext4_xattr_set_entry")
                else:
                    self._cov("e13:ext4_xattr_set_entry_ok")
                    self.inline_data_len = 0


OPS = ["create", "write_inline", "setxattr", "corrupt_ibody", "fallocate"]


def random_op(rng: random.Random) -> SyscallOp:
    name = rng.choice(OPS)
    if name == "write_inline":
        return SyscallOp(name, rng.choice([0, 16, 32, 128]), 0)
    if name == "corrupt_ibody":
        return SyscallOp(name, rng.randint(0, 7), 0)
    if name == "fallocate":
        return SyscallOp(name, 0, rng.choice([64, 512, 0x240FAA3]))
    return SyscallOp(name, 0, 0)


def mutate_program(prog: List[SyscallOp], rng: random.Random) -> List[SyscallOp]:
    out = list(prog)
    r = rng.random()
    if r < 0.55 and len(out) < 12:
        # Insert at random position (including before fallocate) or append
        pos = rng.randint(0, len(out))
        out.insert(pos, random_op(rng))
    elif r < 0.85 and out:
        idx = rng.randrange(len(out))
        out[idx] = random_op(rng)
    elif len(out) > 1:
        out.pop(rng.randrange(len(out)))
    return out


def syz_prog2c(prog: List[SyscallOp]) -> str:
    """Emit a C-like reproducer program from a syzkaller syscall sequence."""
    buf_size = max([1] + [op.arg1 for op in prog if op.name == "write_inline"])
    lines = [
        "#define _GNU_SOURCE",
        "#include <fcntl.h>",
        "#include <sys/xattr.h>",
        "#include <unistd.h>",
        f"static char buf[{buf_size}];",
        "int main(void) {",
        "    int fd = -1;",
    ]
    for op in prog:
        if op.name == "create":
            lines.append('    fd = open("test.img", O_CREAT | O_RDWR, 0644);')
        elif op.name == "write_inline":
            lines.append(f"    write(fd, buf, {op.arg1});")
        elif op.name == "setxattr":
            lines.append('    fsetxattr(fd, "user.k", "v", 1, 0);')
        elif op.name == "corrupt_ibody":
            lines.append(f"    /* corrupted ext4 ibody metadata state (tag={op.arg1}) */")
        elif op.name == "fallocate":
            lines.append(f"    fallocate(fd, 0, 7, 0x{op.arg2:x});")
    lines.append("    return 0;")
    lines.append("}")
    return "\n".join(lines)


def run_fuzzer(guided: bool, budget: int = 1200, seed: int = 42) -> Dict[str, object]:
    rng = random.Random(seed)
    global_edges: Set[str] = set()
    # (program, edge_count_weight) — power schedule favors deeper state-reaching seeds
    corpus: List[Tuple[List[SyscallOp], int]] = [([SyscallOp("create")], 1)]
    crash_exec: int | None = None
    crash_prog: List[SyscallOp] | None = None
    crash_msg = ""
    curve_x: List[int] = []
    curve_cov: List[int] = []

    for it in range(1, budget + 1):
        if guided:
            # Uniformly sample edge-discovering corpus seeds (plus bias toward newest discovery)
            if rng.random() < 0.35:
                base = corpus[-1][0]
            else:
                base = rng.choice(corpus)[0]
            prog = mutate_program(base, rng)
        else:
            prog = [random_op(rng) for _ in range(rng.randint(2, 7))]

        inode = MiniExt4Inode()
        try:
            for op in prog:
                inode.execute(op)
        except KasanViolation as exc:
            global_edges |= inode.edges
            if crash_exec is None:
                crash_exec = it
                crash_prog = prog
                crash_msg = str(exc)

        new_edges = inode.edges - global_edges
        if new_edges:
            global_edges |= new_edges
            if guided:
                corpus.append((prog, len(inode.edges)))

        if it % 100 == 0 or it == 1:
            curve_x.append(it)
            curve_cov.append(len(global_edges))

    return {
        "mode": "coverage_guided" if guided else "blind_random",
        "edges_covered": len(global_edges),
        "corpus_size": len(corpus),
        "first_crash_exec": crash_exec if crash_exec is not None else budget,
        "crash_found": crash_exec is not None,
        "crash_msg": crash_msg,
        "c_reproducer": syz_prog2c(crash_prog) if crash_prog else "",
        "curve_x": curve_x,
        "curve_cov": curve_cov,
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Average executions-to-bug across 10 seeds
    seeds = list(range(10, 20))
    rand_hits, guided_hits = [], []
    rand_found, guided_found = 0, 0
    for s in seeds:
        rand_run = run_fuzzer(guided=False, budget=2500, seed=s)
        guided_run = run_fuzzer(guided=True, budget=2500, seed=s)
        # A run that never crashes counts as the whole budget, so both means are lower bounds
        rand_hits.append(int(rand_run["first_crash_exec"]))
        guided_hits.append(int(guided_run["first_crash_exec"]))
        rand_found += bool(rand_run["crash_found"])
        guided_found += bool(guided_run["crash_found"])

    avg_rand = round(sum(rand_hits) / len(rand_hits), 1)
    avg_guided = round(sum(guided_hits) / len(guided_hits), 1)

    sample_rand = run_fuzzer(guided=False, budget=1000, seed=12)
    sample_guided = run_fuzzer(guided=True, budget=1000, seed=12)

    bar_chart(
        title="Mean Executions to Trigger KASAN OOB Read (ext4_xattr_set_entry)",
        subtitle=f"10 seeds, no crash counts as 2500: blind crashed in {rand_found} of 10 runs, guided in {guided_found} of 10",
        labels=["Blind Random Fuzzer", "Coverage-Guided (KCOV)"],
        values=[avg_rand, avg_guided],
        y_label="Executions to First Crash (lower is better)",
        out_path=out_dir / "fuzz_time_to_crash.svg",
        colors=["#f43f5e", "#34d399"],
    )

    line_chart(
        title="Edge Coverage Growth: Blind Random vs. Coverage-Guided Kernel Fuzzer",
        subtitle="Stateful ext4 inline_data/xattr/fallocate state machine (13 total CFG edges)",
        x_labels=[str(x) for x in sample_guided["curve_x"]],
        series=[
            ("Coverage-Guided (KCOV)", [float(v) for v in sample_guided["curve_cov"]]),
            ("Blind Random", [float(v) for v in sample_rand["curve_cov"]]),
        ],
        y_label="Unique CFG Edges Covered",
        out_path=out_dir / "fuzz_coverage_curve.svg",
    )

    return {
        "avg_execs_to_crash_random": avg_rand,
        "avg_execs_to_crash_guided": avg_guided,
        "runs_crashed_random": rand_found,
        "runs_crashed_guided": guided_found,
        "speedup_x": round(avg_rand / max(avg_guided, 1.0), 2),
        "sample_crash": sample_guided["crash_msg"],
        "sample_c_reproducer": sample_guided["c_reproducer"],
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
