#!/usr/bin/env python3
"""Run all Reports/ and Graduate/ PoCs, regenerate SVG charts, and run -W error unit tests."""

from __future__ import annotations

import py_compile
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    targets = sorted(
        p for group in ("Reports", "Graduate")
        if (ROOT / group).exists()
        for p in (ROOT / group).iterdir()
        if p.is_dir() and (p / "poc.py").exists()
    )
    if not targets:
        print("No PoC directories found under Reports/ or Graduate/", file=sys.stderr)
        return 1

    py_files = [ROOT / "scripts" / "svg_charts.py", ROOT / "scripts" / "verify_all.py"]
    for t in targets:
        py_files.extend(sorted(t.glob("*.py")))

    print(f"[1/3] Bytecode-compiling {len(py_files)} Python files...")
    for f in py_files:
        py_compile.compile(str(f), doraise=True)

    print(f"[2/3] Running {len(targets)} PoC benchmarks & chart generators...")
    t0 = time.perf_counter()
    for t in targets:
        rel = t.relative_to(ROOT)
        proc = subprocess.run(
            [sys.executable, "-W", "error", str(t / "poc.py")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            print(f"FAIL PoC {rel}:\n{proc.stdout}\n{proc.stderr}", file=sys.stderr)
            return proc.returncode
        charts = list((t / "charts").glob("*.svg")) if (t / "charts").exists() else []
        if not charts:
            print(f"FAIL PoC {rel}: no SVG charts generated in {t / 'charts'}", file=sys.stderr)
            return 1
        print(f"  OK {rel} ({len(charts)} SVG chart(s))")

    print(f"[3/3] Running unittest suites (-W error) across {len(targets)} modules...")
    for t in targets:
        rel = t.relative_to(ROOT)
        proc = subprocess.run(
            [sys.executable, "-W", "error", "-m", "unittest", "discover", "-s", str(t), "-p", "test_*.py", "-v"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            print(f"FAIL tests {rel}:\n{proc.stdout}\n{proc.stderr}", file=sys.stderr)
            return proc.returncode
        summary = [ln for ln in proc.stderr.splitlines() if ln.startswith("Ran ") or ln == "OK"]
        print(f"  OK {rel}: {' | '.join(summary)}")

    elapsed = time.perf_counter() - t0
    print(f"\nALL {len(targets)} MODULES VERIFIED in {elapsed:.2f}s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
