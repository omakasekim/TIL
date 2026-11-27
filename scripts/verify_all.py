#!/usr/bin/env python3
"""Parallel verification harness for all TIL Reports (185) and stdlib CLI tools (20)."""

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
PYTEST_ONLY_TOOLS = {"math-video-engine"}


def verify_report(mod_dir: Path) -> Tuple[str, bool, str]:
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


def verify_cli_tool(tool_dir: Path) -> Tuple[str, bool, str]:
    rel = tool_dir.name
    proc = subprocess.run(
        [sys.executable, "-W", "error", "-m", "unittest", "discover", "tests"],
        cwd=str(tool_dir),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return rel, False, f"unittest failed:\n{proc.stdout}\n{proc.stderr}"
    ran = [ln for ln in proc.stderr.splitlines() if ln.startswith("Ran ")]
    return rel, True, ran[-1] if ran else "OK"


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--no-tools"]
    include_tools = "--no-tools" not in sys.argv[1:] and not args
    selected = args if args else list(GROUPS)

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

    print(f"=== Verifying {len(targets)} Reports modules (-W error) ===")
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for rel, ok, info in ex.map(verify_report, targets):
            if ok:
                print(f"  OK {rel}: {info}")
            else:
                print(f"FAIL {rel}: {info}", file=sys.stderr)
                failures.append((rel, info))

    cli_count = 0
    if include_tools:
        tools = sorted(
            p for p in ROOT.iterdir()
            if p.is_dir()
            and (p / "tests").is_dir()
            and (p / "pyproject.toml").exists()
            and p.name not in PYTEST_ONLY_TOOLS
        )
        cli_count = len(tools)
        print(f"\n=== Verifying {cli_count} stdlib CLI tools (-W error) ===")
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            for rel, ok, info in ex.map(verify_cli_tool, tools):
                if ok:
                    print(f"  OK {rel}: {info}")
                else:
                    print(f"FAIL {rel}: {info}", file=sys.stderr)
                    failures.append((rel, info))

    elapsed = time.perf_counter() - t0
    total = len(targets) + cli_count
    if failures:
        print(f"\nFAILED {len(failures)}/{total} targets in {elapsed:.2f}s.", file=sys.stderr)
        return 1
    print(f"\nALL {total} TARGETS ({len(targets)} Reports + {cli_count} CLI tools) VERIFIED in {elapsed:.2f}s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
