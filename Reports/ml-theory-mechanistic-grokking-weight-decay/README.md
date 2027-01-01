# Mechanistic Interpretability of Grokking & Weight Decay on Modular Addition

> **Level:** PhD Year 4

## 1. Technical Overview

**Grokking** is the delayed generalization phenomenon in which a neural network trained on algorithmic tasks such as modular addition $(a + b) \bmod p$ rapidly memorizes the training split to 100% accuracy while remaining near chance on validation data, and then—hundreds of epochs later—abruptly transitions to high validation accuracy under L2 weight decay:

- **Quadratic-Activation Modular MLP:** Implements a 1-hidden-layer quadratic network $h(a, b) = (W_{\text{in}}[a] + W_{\text{in}}[b])^2$, $\text{logits} = W_{\text{out}} h$ on $(a + b) \bmod 13$ (109 training pairs, 60 held-out validation pairs) trained from scratch with full-batch AdamW in pure Python.
- **Weight Decay as Circuit-Selection Pressure:** Compares zero weight decay ($\lambda = 0.0$) against strong decoupled weight decay ($\lambda = 2.0$). Both runs start at the same small norm and fit the training split. Without weight decay, the norm grows to $\|W\|_2 = 23.93$ and validation accuracy stays at 63.3%. With weight decay, the norm is held at 14.28 and validation accuracy reaches 93.3%.
- **Mechanistic Discrete Fourier Transform (DFT) Analysis:** Computes the per-frequency power spectrum of the learned token embeddings $W_{\text{in}}$ across $k \in \{0, \dots, 6\}$. Summed over neurons, the energy is *not* sparse: it spreads over all six non-zero frequencies (8.6% to 19.8% each). The structure is inside each neuron: the strongest frequency of a neuron holds **87.4%** of its energy on average with weight decay, against 72.2% without and 39.5% in the untrained network. One frequency per neuron is what the identity $\cos(\omega(a+b)) = \cos(\omega a)\cos(\omega b) - \sin(\omega a)\sin(\omega b)$ needs.

```mermaid
flowchart LR
    A["One-Hot Inputs (a, b) mod 13"] --> B["Tied Embedding W_in[a] + W_in[b]"]
    B --> C["Quadratic Activation h = (.)^2"]
    C --> D["Linear Readout W_out @ h -> Softmax"]
    D --> E["AdamW + Weight Decay (lambda = 2.0)"]
    E --> F["Lower Norm, Neurons Near a Single Fourier Frequency"]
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

### Embedding Frequencies Before and After Training

| Network | $k=0$ share | Share of Strongest Frequency per Neuron |
| :--- | ---: | ---: |
| Untrained | 10.80% | 39.5% |
| $\lambda = 0.0$, epoch 320 | 3.36% | 72.2% |
| $\lambda = 2.0$, epoch 320 | 2.22% | **87.4%** |

### Delayed Generalization Trajectory ($\lambda = 2.0$)

| Epoch | Train Accuracy | Val Accuracy | L2 Weight Norm | Regime |
| :--- | ---: | ---: | ---: | :--- |
| 1 | 14.7% | 10.0% | 4.875 | Initialization |
| 20 | 84.4% | 35.0% | 9.915 | Fitting train split |
| 40 | **100.0%** | 66.7% | 13.437 | Training split fitted |
| 80 | 100.0% | 78.3% | 13.657 | Validation still rising |
| 120 | 100.0% | **91.7%** | 13.828 | Validation above 90% |
| 160 | 100.0% | 90.0% | 13.858 | Fluctuating |
| 200 | 100.0% | 88.3% | 13.894 | Fluctuating |
| 240 | 100.0% | 83.3% | 13.999 | Fluctuating |
| 280 | 100.0% | 90.0% | 14.168 | Fluctuating |
| 320 | 100.0% | **93.3%** | 14.277 | End of run |

At this small scale ($p = 13$) the effect is a mild form of grokking: validation accuracy is already 66.7% when training accuracy reaches 100%, rises for another 80 epochs, and then moves between 83% and 93%. One validation pair is 1.7 points.

![Grokking Phase Transition](charts/grokking_phase_transition.svg)

![Fourier Circuit Spectrum](charts/fourier_circuit_spectrum.svg)
