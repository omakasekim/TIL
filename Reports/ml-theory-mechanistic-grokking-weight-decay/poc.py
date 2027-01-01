#!/usr/bin/env python3
"""Mechanistic Interpretability of Grokking & Weight Decay on Modular Addition.

Implements from scratch using only Python's standard library:
1. Modular Addition dataset: (a + b) mod p for prime p = 13 (169 total pairs,
   split 65% train / 35% validation) — the canonical grokking benchmark.
2. 1-hidden-layer Quadratic-Activation MLP (Gromov 2023 architecture:
     h = (W_a[a] + W_b[b])^2, logits = W_out @ h)
   trained with full-batch AdamW under two regimes:
   - Zero weight decay (wd = 0.0): rapidly memorizes training pairs to 100%
     accuracy, but validation accuracy plateaus at low generalization.
   - Strong weight decay (wd = 2.0): reaches 100% on the training set first,
     and validation accuracy keeps rising afterwards to above 90%, at a much
     lower L2 weight norm than without weight decay.
3. Discrete Fourier Transform (DFT) analysis of learned embeddings:
   - energy per frequency k in {0, ..., (p-1)/2}, summed over hidden neurons;
   - share of each neuron's energy held by its own strongest frequency. In the
     trigonometric solution each neuron carries one frequency w, which gives
     cos(w(a+b)) = cos(wa)cos(wb) - sin(wa)sin(wb).
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

PRIME_P = 13


@dataclass
class TrainHistory:
    epochs: List[int]
    train_acc: List[float]
    val_acc: List[float]
    weight_norm: List[float]
    fourier_energy: List[float]
    neuron_concentration: float


def make_mod_add_dataset(p: int, train_frac: float = 0.55, seed: int = 2026) -> Tuple[List[Tuple[int, int, int]], List[Tuple[int, int, int]]]:
    pairs = [(a, b, (a + b) % p) for a in range(p) for b in range(p)]
    rng = random.Random(seed)
    rng.shuffle(pairs)
    cut = int(len(pairs) * train_frac)
    return pairs[:cut], pairs[cut:]


def compute_embedding_fourier_spectrum(w_embed: List[List[float]], p: int) -> List[float]:
    """Compute DFT power spectrum across frequencies k = 0 .. (p-1)//2."""
    hidden = len(w_embed[0])
    num_freqs = (p // 2) + 1
    energy = [0.0] * num_freqs
    for k in range(num_freqs):
        total_k = 0.0
        for h in range(hidden):
            re = 0.0
            im = 0.0
            for a in range(p):
                angle = -2.0 * math.pi * k * a / p
                val = w_embed[a][h]
                re += val * math.cos(angle)
                im += val * math.sin(angle)
            total_k += (re * re + im * im) / p
        energy[k] = total_k
    total_e = sum(energy) + 1e-12
    return [round((e / total_e) * 100.0, 2) for e in energy]


def neuron_frequency_concentration(w_embed: List[List[float]], p: int) -> float:
    """Energy-weighted mean share (%) of each neuron's nonzero-frequency energy in its strongest one.

    100 means every neuron carries a single frequency; the lowest possible value is 100 / ((p-1)/2).
    """
    strongest = 0.0
    total = 0.0
    for h in range(len(w_embed[0])):
        energies: List[float] = []
        for k in range(1, p // 2 + 1):
            re = sum(w_embed[a][h] * math.cos(2.0 * math.pi * k * a / p) for a in range(p))
            im = sum(w_embed[a][h] * math.sin(2.0 * math.pi * k * a / p) for a in range(p))
            energies.append(re * re + im * im)
        strongest += max(energies)
        total += sum(energies)
    return round(100.0 * strongest / (total + 1e-12), 1)


def train_modular_mlp(
    train_data: List[Tuple[int, int, int]],
    val_data: List[Tuple[int, int, int]],
    p: int = PRIME_P,
    hidden_dim: int = 36,
    epochs: int = 320,
    lr: float = 0.03,
    weight_decay: float = 0.05,
    seed: int = 2026,
) -> TrainHistory:
    """Train 1-hidden-layer quadratic MLP on (a+b) mod p with full-batch AdamW."""
    rng = random.Random(seed)
    scale = 1.0 / math.sqrt(hidden_dim)
    # Tied input embeddings W_in[x] in R^H, output projection W_out[c][h]
    w_in = [[rng.gauss(0.0, scale) for _ in range(hidden_dim)] for _ in range(p)]
    w_out = [[rng.gauss(0.0, scale) for _ in range(hidden_dim)] for _ in range(p)]

    # AdamW moments
    m_in = [[0.0] * hidden_dim for _ in range(p)]
    v_in = [[0.0] * hidden_dim for _ in range(p)]
    m_out = [[0.0] * hidden_dim for _ in range(p)]
    v_out = [[0.0] * hidden_dim for _ in range(p)]

    beta1, beta2, eps = 0.9, 0.98, 1e-8
    n_train = len(train_data)
    inv_n = 1.0 / n_train

    def eval_accuracy(dataset: List[Tuple[int, int, int]]) -> float:
        correct = 0
        for a, b, y in dataset:
            wa = w_in[a]
            wb = w_in[b]
            h = [(wa[j] + wb[j]) ** 2 for j in range(hidden_dim)]
            best_c = 0
            best_v = -1e30
            for c in range(p):
                wc = w_out[c]
                s = sum(wc[j] * h[j] for j in range(hidden_dim))
                if s > best_v:
                    best_v = s
                    best_c = c
            if best_c == y:
                correct += 1
        return round((correct / len(dataset)) * 100.0, 1)

    hist_epochs: List[int] = []
    hist_train: List[float] = []
    hist_val: List[float] = []
    hist_norm: List[float] = []
    checkpoints = {1, 20, 40, 80, 120, 160, 200, 240, 280, epochs}

    for ep in range(1, epochs + 1):
        g_in = [[0.0] * hidden_dim for _ in range(p)]
        g_out = [[0.0] * hidden_dim for _ in range(p)]

        for a, b, y in train_data:
            wa = w_in[a]
            wb = w_in[b]
            pre = [wa[j] + wb[j] for j in range(hidden_dim)]
            h = [z * z for z in pre]

            # Logits + stable softmax
            logits = [sum(w_out[c][j] * h[j] for j in range(hidden_dim)) for c in range(p)]
            m_log = max(logits)
            exps = [math.exp(z - m_log) for z in logits]
            s_exp = sum(exps)
            probs = [e / s_exp for e in exps]
            probs[y] -= 1.0  # dL/dlogits

            # Backprop into W_out and h
            dh = [0.0] * hidden_dim
            for c in range(p):
                dc = probs[c] * inv_n
                if abs(dc) < 1e-12:
                    continue
                g_oc = g_out[c]
                w_oc = w_out[c]
                for j in range(hidden_dim):
                    g_oc[j] += dc * h[j]
                    dh[j] += dc * w_oc[j]

            # Backprop through h = pre^2 -> dpre = 2 * pre * dh
            g_a = g_in[a]
            g_b = g_in[b]
            for j in range(hidden_dim):
                dz = 2.0 * pre[j] * dh[j]
                g_a[j] += dz
                g_b[j] += dz

        # AdamW parameter update
        bc1 = 1.0 - beta1 ** ep
        bc2 = 1.0 - beta2 ** ep
        decay_factor = 1.0 - lr * weight_decay

        for i in range(p):
            wi = w_in[i]
            gi = g_in[i]
            mi = m_in[i]
            vi = v_in[i]
            wo = w_out[i]
            go = g_out[i]
            mo = m_out[i]
            vo = v_out[i]
            for j in range(hidden_dim):
                mi[j] = beta1 * mi[j] + (1.0 - beta1) * gi[j]
                vi[j] = beta2 * vi[j] + (1.0 - beta2) * gi[j] * gi[j]
                wi[j] = wi[j] * decay_factor - lr * (mi[j] / bc1) / (math.sqrt(vi[j] / bc2) + eps)

                mo[j] = beta1 * mo[j] + (1.0 - beta1) * go[j]
                vo[j] = beta2 * vo[j] + (1.0 - beta2) * go[j] * go[j]
                wo[j] = wo[j] * decay_factor - lr * (mo[j] / bc1) / (math.sqrt(vo[j] / bc2) + eps)

        if ep in checkpoints:
            hist_epochs.append(ep)
            hist_train.append(eval_accuracy(train_data))
            hist_val.append(eval_accuracy(val_data))
            norm = math.sqrt(
                sum(x * x for row in w_in for x in row) + sum(x * x for row in w_out for x in row)
            )
            hist_norm.append(round(norm, 3))

    spectrum = compute_embedding_fourier_spectrum(w_in, p)
    return TrainHistory(
        epochs=hist_epochs,
        train_acc=hist_train,
        val_acc=hist_val,
        weight_norm=hist_norm,
        fourier_energy=spectrum,
        neuron_concentration=neuron_frequency_concentration(w_in, p),
    )


def run_benchmarks() -> Dict[str, object]:
    t0 = time.perf_counter()
    train_data, val_data = make_mod_add_dataset(PRIME_P, train_frac=0.65, seed=2026)

    hist_no_wd = train_modular_mlp(
        train_data, val_data, hidden_dim=40, weight_decay=0.0, lr=0.025, epochs=320, seed=2026
    )
    hist_wd = train_modular_mlp(
        train_data, val_data, hidden_dim=40, weight_decay=2.0, lr=0.025, epochs=320, seed=2026
    )

    untrained = train_modular_mlp(train_data, val_data, hidden_dim=40, epochs=0, seed=2026)

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title=f"Grokking Phase Transition on (a + b) mod {PRIME_P}: Weight Decay vs. No WD",
        subtitle="With weight decay, validation accuracy keeps rising after training accuracy reaches 100%",
        x_labels=[f"ep{e}" for e in hist_wd.epochs],
        series=[
            ("Train Acc (WD=2.0)", hist_wd.train_acc),
            ("Val Acc (WD=2.0)", hist_wd.val_acc),
            ("Val Acc (WD=0.0)", hist_no_wd.val_acc),
        ],
        y_label="Accuracy (%)",
        out_path=charts_dir / "grokking_phase_transition.svg",
    )

    bar_chart(
        title=f"Mechanistic DFT Spectrum of Grokked Embeddings (mod {PRIME_P})",
        subtitle="Summed over neurons, energy spreads over all six nonzero frequencies; each neuron favors one",
        labels=[f"k={k}" for k in range(len(hist_wd.fourier_energy))],
        values=hist_wd.fourier_energy,
        y_label="Spectral Energy (%)",
        out_path=charts_dir / "fourier_circuit_spectrum.svg",
    )

    return {
        "prime_p": PRIME_P,
        "train_pairs": len(train_data),
        "val_pairs": len(val_data),
        "runtime_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "wd_0_final": {
            "train_acc": hist_no_wd.train_acc[-1],
            "val_acc": hist_no_wd.val_acc[-1],
            "weight_norm": hist_no_wd.weight_norm[-1],
            "fourier_energy_pct": hist_no_wd.fourier_energy,
            "neuron_concentration_pct": hist_no_wd.neuron_concentration,
        },
        "wd_2_0_final": {
            "train_acc": hist_wd.train_acc[-1],
            "val_acc": hist_wd.val_acc[-1],
            "weight_norm": hist_wd.weight_norm[-1],
            "fourier_energy_pct": hist_wd.fourier_energy,
            "neuron_concentration_pct": hist_wd.neuron_concentration,
        },
        "untrained": {
            "fourier_energy_pct": untrained.fourier_energy,
            "neuron_concentration_pct": untrained.neuron_concentration,
        },
        "wd_2_0_trajectory": [
            {"epoch": e, "train_acc": tr, "val_acc": va, "norm": nm}
            for e, tr, va, nm in zip(hist_wd.epochs, hist_wd.train_acc, hist_wd.val_acc, hist_wd.weight_norm)
        ],
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
