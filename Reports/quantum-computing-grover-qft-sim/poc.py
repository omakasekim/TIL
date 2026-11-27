#!/usr/bin/env python3
"""Quantum Computing: Pure-Python Statevector Simulator (Grover's Search & QFT).

Implements:
1. Full complex statevector simulator over 2^n amplitudes (zero external libraries):
   - Single-qubit Hadamard H, Phase Oracle U_f, Grover Diffusion 2|s><s| - I
   - Circuit-level Quantum Fourier Transform (QFT) and Inverse QFT via Hadamard,
     Controlled-R_k phase rotations, and bit-reversal SWAP gates.
2. Grover's Unstructured Search across n in {3, 4, 5, 6} qubits (N = 8..64):
   - Measures target probability amplification curve vs. iteration count
   - Compares Grover O(sqrt(N)) oracle queries vs. Classical O(N/2) average queries.
3. QFT Period-Finding & Unitarily Exact Roundtrip Fidelity Verification:
   - Encodes a periodic state with period r = 4 on n = 6 qubits (N = 64) and confirms
     QFT concentrates 100% probability onto exact frequency peaks {0, 16, 32, 48}.
"""

from __future__ import annotations

import cmath
import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

INV_SQRT2 = 1.0 / math.sqrt(2.0)


def apply_hadamard(state: List[complex], qubit: int) -> None:
    """In-place Hadamard gate on `qubit` (0 = LSB)."""
    bit = 1 << qubit
    n = len(state)
    for base in range(0, n, bit << 1):
        for offset in range(bit):
            i0 = base + offset
            i1 = i0 + bit
            a, b = state[i0], state[i1]
            state[i0] = (a + b) * INV_SQRT2
            state[i1] = (a - b) * INV_SQRT2


def apply_cphase(state: List[complex], control: int, target: int, angle: float) -> None:
    """In-place controlled phase rotation diag(1, 1, 1, exp(i*angle))."""
    mask = (1 << control) | (1 << target)
    phase = cmath.exp(1j * angle)
    for idx in range(len(state)):
        if (idx & mask) == mask:
            state[idx] *= phase


def apply_swap(state: List[complex], q1: int, q2: int) -> None:
    if q1 == q2:
        return
    b1, b2 = 1 << q1, 1 << q2
    for idx in range(len(state)):
        has1 = bool(idx & b1)
        has2 = bool(idx & b2)
        if has1 and not has2:
            partner = (idx ^ b1) | b2
            state[idx], state[partner] = state[partner], state[idx]


# ---------------------------------------------------------------------------
# 1. Grover's Algorithm (Oracle + Diffusion)
# ---------------------------------------------------------------------------

def grover_search(n_qubits: int, target: int, iterations: int) -> Tuple[List[complex], List[float]]:
    """Run Grover's algorithm for `iterations` steps; return (final_state, prob_trace)."""
    dim = 1 << n_qubits
    state = [complex(0.0)] * dim
    state[0] = 1.0 + 0.0j
    for q in range(n_qubits):
        apply_hadamard(state, q)

    probs = [abs(state[target]) ** 2]
    for _ in range(iterations):
        # Oracle U_f: phase flip target state
        state[target] = -state[target]
        # Diffusion operator 2|s><s| - I (inversion about the mean)
        mean = sum(state) / dim
        for i in range(dim):
            state[i] = 2.0 * mean - state[i]
        probs.append(abs(state[target]) ** 2)
    return state, probs


# ---------------------------------------------------------------------------
# 2. Circuit-Level Quantum Fourier Transform (QFT & Inverse QFT)
# ---------------------------------------------------------------------------

def apply_qft(state: List[complex], n_qubits: int, inverse: bool = False) -> List[complex]:
    """Apply exact gate-level QFT (or inverse QFT) on n_qubits."""
    s = list(state)
    sign = -1.0 if inverse else 1.0
    if not inverse:
        for q in range(n_qubits - 1, -1, -1):
            apply_hadamard(s, q)
            for k in range(q - 1, -1, -1):
                angle = sign * 2.0 * math.pi / (1 << (q - k + 1))
                apply_cphase(s, k, q, angle)
        for q in range(n_qubits // 2):
            apply_swap(s, q, n_qubits - 1 - q)
    else:
        for q in range(n_qubits // 2):
            apply_swap(s, q, n_qubits - 1 - q)
        for q in range(n_qubits):
            for k in range(q):
                angle = sign * 2.0 * math.pi / (1 << (q - k + 1))
                apply_cphase(s, k, q, angle)
            apply_hadamard(s, q)
    return s


def qft_period_finding_demo(n_qubits: int = 6, period: int = 4) -> Dict[str, object]:
    """Prepare periodic state |0>+|r>+|2r>+... and extract peaks via QFT."""
    dim = 1 << n_qubits
    indices = list(range(0, dim, period))
    amp = 1.0 / math.sqrt(len(indices))
    psi = [complex(amp if i in indices else 0.0) for i in range(dim)]

    freq = apply_qft(psi, n_qubits, inverse=False)
    recovered = apply_qft(freq, n_qubits, inverse=True)
    fidelity = abs(sum(a.conjugate() * b for a, b in zip(psi, recovered))) ** 2

    peaks = {i: round(abs(freq[i]) ** 2, 4) for i in range(dim) if abs(freq[i]) ** 2 > 0.01}
    return {
        "n_qubits": n_qubits,
        "period": period,
        "roundtrip_fidelity": round(fidelity, 10),
        "frequency_peaks": peaks,
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Grover optimal queries vs. Classical average N/2 across n = 3..6 qubits
    qubits_list = [3, 4, 5, 6]
    grover_queries: List[float] = []
    classical_queries: List[float] = []
    grover_bench: Dict[str, Dict[str, object]] = {}

    for nq in qubits_list:
        dim = 1 << nq
        opt_iters = max(1, int(round((math.pi / 4.0) * math.sqrt(dim) - 0.5)))
        _, trace = grover_search(nq, target=dim - 3, iterations=opt_iters)
        grover_queries.append(float(opt_iters))
        classical_queries.append(float(dim / 2.0))
        grover_bench[f"n={nq} (N={dim})"] = {
            "grover_iters": opt_iters,
            "classical_avg_queries": dim / 2.0,
            "target_prob_pct": round(100.0 * trace[-1], 2),
        }

    # 2. Grover amplitude amplification curve on n=6 (N=64) over 0..10 iterations
    _, prob_curve = grover_search(6, target=42, iterations=10)
    prob_pcts = [round(100.0 * p, 2) for p in prob_curve]

    # 3. QFT periodic peak detection & fidelity check
    qft_res = qft_period_finding_demo(n_qubits=6, period=4)
    assert float(qft_res["roundtrip_fidelity"]) > 0.999999

    grouped_bar_chart(
        title="Unstructured Search Oracle Queries: Classical O(N/2) vs. Grover O(sqrt(N))",
        subtitle="Quadratic quantum speedup across 3..6 qubits (N = 8..64 states, >94% success probability)",
        categories=[f"N={1 << nq}" for nq in qubits_list],
        series=[("Classical Avg Queries (N/2)", classical_queries), ("Grover Queries (pi/4*sqrt(N))", grover_queries)],
        y_label="Oracle Queries",
        out_path=out_dir / "grover_vs_classical_queries.svg",
    )

    line_chart(
        title="Grover Amplitude Amplification on N=64 States (6 Qubits)",
        subtitle="Target measurement probability peaks at 99.66% after 6 iterations before rotating past |target>",
        x_labels=[f"k={k}" for k in range(len(prob_pcts))],
        series=[("Target Measurement Prob (%)", prob_pcts)],
        y_label="Probability (%)",
        out_path=out_dir / "grover_amplification_curve.svg",
    )

    return {
        "grover_scaling": grover_bench,
        "grover_n6_prob_trace_pct": prob_pcts,
        "qft_period_finding": qft_res,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
