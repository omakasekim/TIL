#!/usr/bin/env python3
"""Variational Quantum Eigensolver (VQE) & Barren Plateaus in Parameterized Circuits.

Implements:
1. Exact pure-Python complex statevector simulator for n-qubit parameterized
   quantum circuits (2^n amplitudes): R_y(theta) and CNOT entangling layers in a Hardware-Efficient Ansatz (HEA).
2. VQE Ground-State Optimization with Exact Parameter-Shift Rule Gradients:
   dE/dtheta_k = 0.5 * (E(theta_k + pi/2) - E(theta_k - pi/2))
   for the 2-qubit Transverse-Field Ising Hamiltonian H = -Z_0 Z_1 - 0.5*(X_0 + X_1),
   converging to the exact analytical ground state energy E_0 = -sqrt(2) = -1.414214.
3. Barren Plateau Empirical Scaling Study (McClean et al. / Cerezo et al.):
   Measures gradient variance Var[dC/dtheta_0] across random parameter
   initializations for n in {2, 3, 4, 5, 6, 7} qubits, contrasting:
   - Global Cost Function C_G = 1 - |<0^n|psi(theta)>|^2 (exponential decay, ~3x per added qubit)
   - Local Cost Function  C_L = 0.5 * (1 - (1/n) sum_j <Z_j>) (slower, polynomial decay)
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


def apply_ry(state: List[complex], n_qubits: int, target: int, theta: float) -> None:
    """In-place R_y(theta) gate on qubit `target` (0 = MSB)."""
    c = math.cos(theta * 0.5)
    s = math.sin(theta * 0.5)
    bit = 1 << (n_qubits - 1 - target)
    dim = 1 << n_qubits
    step = bit << 1
    for base in range(0, dim, step):
        for offset in range(bit):
            i0 = base + offset
            i1 = i0 + bit
            a0, a1 = state[i0], state[i1]
            state[i0] = c * a0 - s * a1
            state[i1] = s * a0 + c * a1


def apply_cnot(state: List[complex], n_qubits: int, control: int, target: int) -> None:
    """In-place CNOT gate."""
    c_bit = 1 << (n_qubits - 1 - control)
    t_bit = 1 << (n_qubits - 1 - target)
    dim = 1 << n_qubits
    for idx in range(dim):
        if (idx & c_bit) and not (idx & t_bit):
            j = idx | t_bit
            state[idx], state[j] = state[j], state[idx]


def run_hea_circuit(n_qubits: int, depth: int, params: Sequence[float]) -> List[complex]:
    """Prepare |psi(theta)> using Hardware-Efficient Ansatz: [R_y layer -> CNOT chain] x depth."""
    state = [0j] * (1 << n_qubits)
    state[0] = 1.0 + 0j
    p_idx = 0
    for _ in range(depth):
        for q in range(n_qubits):
            apply_ry(state, n_qubits, q, params[p_idx])
            p_idx += 1
        for q in range(n_qubits - 1):
            apply_cnot(state, n_qubits, q, q + 1)
    return state


def cost_global_zero(state: Sequence[complex]) -> float:
    """Global cost C_G = 1 - |<0...0 | psi>|^2 (exhibits barren plateau for all depths)."""
    return 1.0 - (state[0].real * state[0].real + state[0].imag * state[0].imag)


def cost_local_z(state: Sequence[complex], n_qubits: int) -> float:
    """Local cost C_L = 0.5 * (1 - (1/n) * sum_q <Z_q>) (avoids barren plateau at shallow depth)."""
    dim = 1 << n_qubits
    exp_sum = 0.0
    for idx, amp in enumerate(state):
        prob = amp.real * amp.real + amp.imag * amp.imag
        if prob == 0.0:
            continue
        # Count +1 for 0-bit and -1 for 1-bit across n_qubits: n - 2*popcount(idx)
        z_sum = n_qubits - 2 * idx.bit_count()
        exp_sum += prob * z_sum
    avg_z = exp_sum / n_qubits
    return 0.5 * (1.0 - avg_z)


def ising_2q_energy(params: Sequence[float]) -> float:
    """Exact expectation <psi(theta)| H |psi(theta)> for H = -Z0*Z1 - 0.5*(X0 + X1)."""
    st = run_hea_circuit(2, 2, params)
    # <Z0 Z1>: +1 for |00>, |11>; -1 for |01>, |10>
    p00 = abs(st[0]) ** 2
    p01 = abs(st[1]) ** 2
    p10 = abs(st[2]) ** 2
    p11 = abs(st[3]) ** 2
    zz = (p00 + p11) - (p01 + p10)
    # <X0>: 2 * Re(conj(a00)*a10 + conj(a01)*a11)
    x0 = 2.0 * ((st[0].conjugate() * st[2]).real + (st[1].conjugate() * st[3]).real)
    # <X1>: 2 * Re(conj(a00)*a01 + conj(a10)*a11)
    x1 = 2.0 * ((st[0].conjugate() * st[1]).real + (st[2].conjugate() * st[3]).real)
    return -zz - 0.5 * (x0 + x1)


def run_vqe_ising(steps: int = 60, lr: float = 0.4, seed: int = 42) -> Tuple[List[float], float]:
    """Optimize 2-qubit TFIM ground state using exact Parameter-Shift Rule gradients."""
    rng = random.Random(seed)
    params = [rng.uniform(0.0, 2.0 * math.pi) for _ in range(4)]
    energies: List[float] = []
    shift = math.pi * 0.5

    for _ in range(steps):
        energies.append(ising_2q_energy(params))
        grads = [0.0] * len(params)
        for k in range(len(params)):
            p_plus = list(params)
            p_plus[k] += shift
            p_minus = list(params)
            p_minus[k] -= shift
            grads[k] = 0.5 * (ising_2q_energy(p_plus) - ising_2q_energy(p_minus))
        for k in range(len(params)):
            params[k] -= lr * grads[k]
    energies.append(ising_2q_energy(params))
    return energies, energies[-1]


def measure_barren_plateau(n_qubits: int, depth: int = 2, samples: int = 1000, seed: int = 42) -> Tuple[float, float]:
    """Estimate Var[dC/dtheta_0] via Parameter-Shift Rule for Global vs. Local cost."""
    rng = random.Random(seed + n_qubits * 17)
    n_params = n_qubits * depth
    shift = math.pi * 0.5
    g_grads: List[float] = []
    l_grads: List[float] = []

    for _ in range(samples):
        theta = [rng.uniform(0.0, 2.0 * math.pi) for _ in range(n_params)]
        tp = list(theta)
        tp[0] += shift
        tm = list(theta)
        tm[0] -= shift
        st_p = run_hea_circuit(n_qubits, depth, tp)
        st_m = run_hea_circuit(n_qubits, depth, tm)
        g_grads.append(0.5 * (cost_global_zero(st_p) - cost_global_zero(st_m)))
        l_grads.append(0.5 * (cost_local_z(st_p, n_qubits) - cost_local_z(st_m, n_qubits)))

    def _var(xs: Sequence[float]) -> float:
        m = sum(xs) / len(xs)
        return sum((x - m) ** 2 for x in xs) / len(xs)

    return _var(g_grads), _var(l_grads)


def run_benchmarks() -> Dict[str, object]:
    # 1. VQE optimization of 2-qubit Ising Hamiltonian (exact ground state = -sqrt(2) = -1.414214)
    energies, final_e = run_vqe_ising(steps=60, lr=0.4, seed=42)
    exact_e0 = -math.sqrt(2.0)

    # 2. Barren plateau scaling across n in {2, 3, 4, 5, 6, 7} qubits (depth = 2)
    bp_rows: List[Dict[str, object]] = []
    for n in (2, 3, 4, 5, 6, 7):
        var_g, var_l = measure_barren_plateau(n_qubits=n, depth=2, samples=1000, seed=42)
        bp_rows.append(
            {
                "n_qubits": n,
                "global_var": round(var_g, 6),
                "local_var": round(var_l, 6),
                "neg_log10_global_var": round(-math.log10(max(var_g, 1e-12)), 2),
                "neg_log10_local_var": round(-math.log10(max(var_l, 1e-12)), 2),
                "local_over_global_x": round(var_l / max(var_g, 1e-12), 1),
            }
        )

    return {
        "vqe_ising": {
            "exact_ground_energy": round(exact_e0, 6),
            "vqe_final_energy": round(final_e, 6),
            "abs_error": round(abs(final_e - exact_e0), 6),
            "energy_curve_samples": [round(energies[i], 4) for i in (0, 10, 20, 30, 40, 50, 60)],
        },
        "barren_plateau_rows": bp_rows,
    }


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    line_chart(
        title="Barren Plateau Scaling: -log10(Var[dC/dtheta]) vs. Qubit Count",
        subtitle="Higher = steeper exponential gradient vanishing (Global cost decays ~3^-n; Local avoids plateau)",
        x_labels=[f"n={r['n_qubits']}" for r in res["barren_plateau_rows"]],
        series=[
            ("Global Cost (-log10 Var)", [r["neg_log10_global_var"] for r in res["barren_plateau_rows"]]),
            ("Local Cost (-log10 Var)", [r["neg_log10_local_var"] for r in res["barren_plateau_rows"]]),
        ],
        y_label="-log10(Gradient Variance)",
        out_path=out_dir / "vqe_barren_plateau_scaling.svg",
    )

    bar_chart(
        title="VQE Ground-State Convergence (2-Qubit Ising H = -Z0Z1 - 0.5(X0+X1))",
        subtitle="Parameter-Shift Rule optimization converges to exact E0 = -1.4142 (plotted as -Energy)",
        labels=["Step 0", "Step 10", "Step 20", "Step 30", "Step 40", "Step 50", "Step 60"],
        values=[round(-e, 4) for e in res["vqe_ising"]["energy_curve_samples"]],
        y_label="-Energy (Target = 1.4142)",
        out_path=out_dir / "vqe_ising_convergence.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
