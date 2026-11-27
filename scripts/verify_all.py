#!/usr/bin/env python3
"""Parallel verification harness for all TIL Reports and 9-year Curriculum modules."""

from __future__ import annotations

import concurrent.futures
import os
import py_compile
import subprocess
import sys
import time
from pathlib import Path
from typing import Tuple

ROOT = Path(__file__).resolve().parent.parent
GROUPS = ("Reports",)
GROUPS = ("Reports",)


def verify_module(mod_dir: Path) -> Tuple[str, bool, str]:
    rel = str(mod_dir.relative_to(ROOT))
    for pyf in sorted(mod_dir.glob("*.py")):
        py_compile.compile(str(pyf), doraise=True)

    p1 = subprocess.run(
        [sys.executable, "-W", "error", str(mod_dir / "poc.py")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    if p1.returncode != 0:
        return rel, False, f"poc.py failed:\n{p1.stdout}\n{p1.stderr}"

    charts = list((mod_dir / "charts").glob("*.svg")) if (mod_dir / "charts").exists() else []
    if not charts:
        return rel, False, "no SVG charts generated in charts/"

    if not (mod_dir / "README.md").exists():
        return rel, False, "missing README.md"

    p2 = subprocess.run(
        [sys.executable, "-W", "error", "-m", "unittest", "discover", "-s", str(mod_dir), "-p", "test_*.py"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    if p2.returncode != 0:
        return rel, False, f"unittest failed:\n{p2.stdout}\n{p2.stderr}"

    ran = [ln for ln in p2.stderr.splitlines() if ln.startswith("Ran ")]
    return rel, True, f"{len(charts)} SVG | {ran[-1] if ran else 'OK'}"


def main() -> int:
    selected = sys.argv[1:] if len(sys.argv) > 1 else list(GROUPS)
    py_compile.compile(str(ROOT / "scripts" / "svg_charts.py"), doraise=True)
    py_compile.compile(str(ROOT / "scripts" / "verify_all.py"), doraise=True)

    targets = sorted(
        p for group in selected
        if (ROOT / group).exists()
        for p in (ROOT / group).iterdir()
        if p.is_dir() and (p / "poc.py").exists()
    )
    if not targets:
        print(f"No PoC directories found in {selected}", file=sys.stderr)
        return 1

    t0 = time.perf_counter()
    workers = min(8, os.cpu_count() or 4)
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for rel, ok, info in ex.map(verify_module, targets):
            if ok:
                print(f"  OK {rel}: {info}")
            else:
                print(f"FAIL {rel}: {info}", file=sys.stderr)
                failures.append((rel, info))

    elapsed = time.perf_counter() - t0
    if failures:
        print(f"\nFAILED {len(failures)}/{len(targets)} modules in {elapsed:.2f}s.", file=sys.stderr)
        return 1
    print(f"\nALL {len(targets)} MODULES VERIFIED in {elapsed:.2f}s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
