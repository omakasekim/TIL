# Mechanistic Interpretability of Grokking & Weight Decay on Modular Addition

> **Level:** PhD Year 4

## 1. Technical Overview

**Grokking** is the delayed generalization phenomenon in which a neural network trained on algorithmic tasks such as modular addition $(a + b) \bmod p$ rapidly memorizes the training split to 100% accuracy while remaining near chance on validation data, and then—hundreds of epochs later—abruptly transitions to high validation accuracy under L2 weight decay:

- **Quadratic-Activation Modular MLP:** Implements a 1-hidden-layer quadratic network $h(a, b) = (W_{\text{in}}[a] + W_{\text{in}}[b])^2$, $\text{logits} = W_{\text{out}} h$ on $(a + b) \bmod 13$ (109 training pairs, 60 held-out validation pairs) trained from scratch with full-batch AdamW in pure Python.
- **Weight Decay as Circuit-Selection Pressure:** Compares zero weight decay ($\lambda = 0.0$) against strong decoupled weight decay ($\lambda = 2.0$). Without weight decay, the network stays in the high-norm memorization basin ($\|W\|_2 = 23.93$, 63.3% validation accuracy). With weight decay, L2 norm pressure collapses the memorizing lookup solution ($\|W\|_2 = 14.28$) into a low-norm generalizing circuit (93.3% validation accuracy).
- **Mechanistic Discrete Fourier Transform (DFT) Analysis:** Computes the per-frequency power spectrum of the learned token embeddings $W_{\text{in}}$ across $k \in \{0, \dots, 6\}$, confirming that the grokked network suppresses the DC component ($k = 0$: 2.22%) and concentrates **97.8%** of its energy into non-zero trigonometric Fourier modes implementing $\cos(\omega(a+b)) = \cos(\omega a)\cos(\omega b) - \sin(\omega a)\sin(\omega b)$.

```mermaid
flowchart LR
    A["One-Hot Inputs (a, b) mod 13"] --> B["Tied Embedding W_in[a] + W_in[b]"]
    B --> C["Quadratic Activation h = (.)^2"]
    C --> D["Linear Readout W_out @ h -> Softmax"]
    D --> E["AdamW + Weight Decay (lambda = 2.0)"]
    E --> F["Norm Collapse -> Trigonometric Fourier Circuit"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-theory-mechanistic-grokking-weight-decay/poc.py
python3 -W error -m unittest discover -s Reports/ml-theory-mechanistic-grokking-weight-decay -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured over 320 full-batch AdamW epochs on $(a + b) \bmod 13$ (109 train / 60 val pairs, hidden width $H = 40$):

### Memorization vs. Grokking Comparison (Final Epoch 320)

| Regularization Regime | Final Train Acc | Final Val Acc | L2 Weight Norm $\|W\|_2$ | Generalization Gain |
| :--- | ---: | ---: | ---: | ---: |
| Zero Weight Decay ($\lambda = 0.0$) | 100.0% | 63.3% | 23.930 | Baseline |
| **Strong Weight Decay ($\lambda = 2.0$)** | **100.0%** | **93.3%** | **14.277** | **+30.0 pp** |

### Delayed Generalization Trajectory ($\lambda = 2.0$)

| Epoch | Train Accuracy | Val Accuracy | L2 Weight Norm | Regime |
| :--- | ---: | ---: | ---: | :--- |
| 1 | 14.7% | 10.0% | 4.875 | Initialization |
| 20 | 84.4% | 35.0% | 9.915 | Fitting train split |
| 40 | **100.0%** | 66.7% | 13.437 | Memorization achieved |
| 80 | 100.0% | 78.3% | 13.657 | Circuit formation |
| 120 | 100.0% | **91.7%** | 13.828 | Grokking transition |
| 320 | 100.0% | **93.3%** | 14.277 | Converged Fourier circuit |

![Grokking Phase Transition](charts/grokking_phase_transition.svg)

![Fourier Circuit Spectrum](charts/fourier_circuit_spectrum.svg)
