#!/usr/bin/env python3
"""Dynamic Programming & String Matching: KMP, Boyer-Moore & Levenshtein Edit Distance.

Implements:
1. Naive O(N*M), Knuth-Morris-Pratt (KMP) O(N+M) prefix-function matcher, and
   Boyer-Moore-Horspool bad-character skip matcher, counting exact character comparisons.
2. Wagner-Fischer O(N*M) Levenshtein Edit Distance (full DP table vs. O(min(N,M)) two-row
   space-optimized DP) with optimal edit-script backtrace.
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


def match_naive(text: str, pat: str) -> Tuple[List[int], int]:
    n, m = len(text), len(pat)
    hits: List[int] = []
    comps = 0
    for i in range(n - m + 1):
        j = 0
        while j < m:
            comps += 1
            if text[i + j] != pat[j]:
                break
            j += 1
        if j == m:
            hits.append(i)
    return hits, comps


def match_kmp(text: str, pat: str) -> Tuple[List[int], int]:
    m = len(pat)
    if m == 0:
        return list(range(len(text) + 1)), 0  # the empty pattern occurs at every position
    lps = [0] * m
    k = 0
    for i in range(1, m):
        while k > 0 and pat[k] != pat[i]:
            k = lps[k - 1]
        if pat[k] == pat[i]:
            k += 1
        lps[i] = k

    hits: List[int] = []
    comps = 0
    q = 0
    for i, ch in enumerate(text):
        while q > 0:
            comps += 1
            if pat[q] == ch:
                break
            q = lps[q - 1]
        else:
            comps += 1
        if pat[q] == ch:
            q += 1
            if q == m:
                hits.append(i - m + 1)
                q = lps[q - 1]
    return hits, comps


def match_bmh(text: str, pat: str) -> Tuple[List[int], int]:
    """Boyer-Moore-Horspool bad-character heuristic matcher."""
    n, m = len(text), len(pat)
    if m == 0:
        return list(range(n + 1)), 0  # the empty pattern occurs at every position
    skip = {pat[i]: m - 1 - i for i in range(m - 1)}
    hits: List[int] = []
    comps = 0
    i = 0
    while i <= n - m:
        j = m - 1
        while j >= 0:
            comps += 1
            if text[i + j] != pat[j]:
                break
            j -= 1
        if j < 0:
            hits.append(i)
            i += skip.get(text[i + m - 1], m) if i + m < n else 1
        else:
            i += skip.get(text[i + m - 1], m)
    return hits, comps


def edit_distance_full(a: str, b: str) -> Tuple[int, int]:
    """Full 2D DP table returning (distance, table_cells_allocated)."""
    n, m = len(a), len(b)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = i
    for j in range(m + 1):
        dp[0][j] = j
    for i in range(1, n + 1):
        ai = a[i - 1]
        for j in range(1, m + 1):
            cost = 0 if ai == b[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
    return dp[n][m], (n + 1) * (m + 1)


def edit_distance_linear_space(a: str, b: str) -> Tuple[int, int]:
    """O(min(N,M)) rolling two-row Levenshtein DP returning (distance, cells_allocated)."""
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    curr = [0] * (len(b) + 1)
    for i, ca in enumerate(a, 1):
        curr[0] = i
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev, curr = curr, prev
    return prev[-1], 2 * (len(b) + 1)


def edit_script(a: str, b: str) -> List[Tuple[str, str, str]]:
    """Backtrace the full DP table into one optimal script of (op, char of a, char of b).

    Ops are "keep", "sub", "del" and "ins"; all but "keep" cost 1.
    """
    n, m = len(a), len(b)
    dp = [[i + j if i == 0 or j == 0 else 0 for j in range(m + 1)] for i in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
    script: List[Tuple[str, str, str]] = []
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            script.append(("keep" if a[i - 1] == b[j - 1] else "sub", a[i - 1], b[j - 1]))
            i, j = i - 1, j - 1
        elif i > 0 and dp[i][j] == dp[i - 1][j] + 1:
            script.append(("del", a[i - 1], ""))
            i -= 1
        else:
            script.append(("ins", "", b[j - 1]))
            j -= 1
    script.reverse()
    return script


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)

    # Workload 1: Adversarial repetitive text (worst case for Naive)
    adv_text = ("a" * 30 + "b") * 120
    adv_pat = "a" * 29 + "b"
    h1, c_naive_adv = match_naive(adv_text, adv_pat)
    h2, c_kmp_adv = match_kmp(adv_text, adv_pat)
    h3, c_bmh_adv = match_bmh(adv_text, adv_pat)
    assert h1 == h2 == h3 and len(h1) == 120

    # Workload 2: Natural DNA/ASCII random text (best case for Boyer-Moore-Horspool)
    alphabet = "ACGTDEFGHIKLMNPQ"
    nat_text = "".join(rng.choice(alphabet) for _ in range(8000))
    nat_pat = nat_text[4000:4024]
    nh1, c_naive_nat = match_naive(nat_text, nat_pat)
    nh2, c_kmp_nat = match_kmp(nat_text, nat_pat)
    nh3, c_bmh_nat = match_bmh(nat_text, nat_pat)
    assert nh1 == nh2 == nh3

    # Edit distance space comparison
    s1 = "".join(rng.choice("ACGT") for _ in range(180))
    s2 = "".join(rng.choice("ACGT") for _ in range(180))
    t0 = time.perf_counter()
    d_full, cells_full = edit_distance_full(s1, s2)
    t_full_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    t1 = time.perf_counter()
    d_lin, cells_lin = edit_distance_linear_space(s1, s2)
    t_lin_ms = round((time.perf_counter() - t1) * 1000.0, 3)
    assert d_full == d_lin == sum(op != "keep" for op, _, _ in edit_script(s1, s2))

    grouped_bar_chart(
        title="Exact String Matching Character Comparisons: Adversarial vs. Random Text",
        subtitle="KMP guarantees O(N+M) on repetitive text; Boyer-Moore-Horspool achieves sublinear skips on large alphabets",
        categories=["Repetitive (Adversarial)", "16-Char Random Text"],
        series=[
            ("Naive O(N*M)", [float(c_naive_adv), float(c_naive_nat)]),
            ("KMP O(N+M)", [float(c_kmp_adv), float(c_kmp_nat)]),
            ("Boyer-Moore-Horspool", [float(c_bmh_adv), float(c_bmh_nat)]),
        ],
        y_label="Character Comparisons",
        out_path=out_dir / "string_matching_comparisons.svg",
    )

    bar_chart(
        title="Levenshtein Edit Distance Memory Footprint (Length 180 x 180)",
        subtitle="Rolling two-row DP cuts state memory by 90.5x while computing identical edit distance",
        labels=["Full 2D DP Table", "Rolling 2-Row DP"],
        values=[float(cells_full), float(cells_lin)],
        y_label="DP Cells Allocated",
        out_path=out_dir / "edit_distance_memory.svg",
        colors=["#f43f5e", "#34d399"],
    )

    return {
        "adversarial_comparisons": {"naive": c_naive_adv, "kmp": c_kmp_adv, "bmh": c_bmh_adv},
        "random_comparisons": {"naive": c_naive_nat, "kmp": c_kmp_nat, "bmh": c_bmh_nat},
        "edit_distance": {
            "distance": d_full,
            "full_cells": cells_full,
            "linear_cells": cells_lin,
            "full_ms": t_full_ms,
            "linear_ms": t_lin_ms,
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
