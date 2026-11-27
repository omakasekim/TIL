# Embedded RTOS: Rate Monotonic Scheduling (RMS) vs. Earliest Deadline First (EDF)

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Hard real-time embedded systems (automotive ECUs, avionics, industrial PLCs) execute periodic tasks $\tau_i = (T_i, C_i)$ where missing a single deadline $D_i = T_i$ is a system failure. Two classical preemptive uniprocessor policies govern schedulability:

1. **Rate Monotonic Scheduling (RMS — Static Priority):** Assigns higher fixed priority to tasks with shorter periods $T_i$. Guaranteed schedulable by the **Liu & Layland** sufficient bound $U = \sum C_i / T_i \le n(2^{1/n} - 1)$ ($\approx 0.7798$ for $n=3$, $\ln 2 \approx 0.693$ as $n \to \infty$), with exact schedulability determined by **Response Time Analysis (RTA)** fixed-point iteration.
2. **Earliest Deadline First (EDF — Dynamic Priority):** Always dispatches the ready job with the earliest absolute deadline. EDF is optimal on a uniprocessor, guaranteeing zero deadline misses whenever $U \le 1.00$.

```mermaid
flowchart LR
    Tasks["Periodic Task Set {(T_i, C_i)}"] --> Check["Compute Total Utilization U = sum(C_i / T_i)"]
    Check --> RMS["RMS (Static Priority: min T_i)\nRTA Exact Test"]
    Check --> EDF["EDF (Dynamic Priority: min Deadline)\nSchedulable iff U <= 1.00"]
    RMS --> Sim["240-Tick Preemptive RTOS Simulator"]
    EDF --> Sim
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements `liu_layland_bound`, exact `rms_response_time_analysis`, and a tick-accurate preemptive `simulate_rtos` engine comparing RMS and EDF across five task sets spanning $U = 0.71$ to $U = 0.99$.
- [`test_poc.py`](test_poc.py): Verifies EDF achieves zero misses at $U = 0.9857$ where RMS RTA fails and misses deadlines, and validates the Liu & Layland formula.

```bash
uv run --python 3.12 python -W error Reports/embedded-rtos-edf-rms/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/embedded-rtos-edf-rms -v
```

---

## 3. Benchmark Results & Visual Analysis

Liu & Layland sufficient bound for $n = 3$: **$U \le 0.7798$**.

| CPU Utilization ($U$) | RMS RTA Schedulable | RMS Misses (240 ticks) | EDF Misses (240 ticks) | RMS Context Switches | EDF Context Switches |
| :--- | :---: | ---: | ---: | ---: | ---: |
| `0.7067` | Yes | 0 | **0** | 22 | 22 |
| `0.8067` | Yes | 0 | **0** | 28 | 27 |
| `0.8952` | **No** | 1 | **0** | 52 | 51 |
| `0.9583` | **No** | 1 | **0** | 30 | 36 |
| `0.9857` | **No** | 2 | **0** | 36 | 39 |

EDF sustains **0 deadline misses** all the way up to **98.6% CPU utilization**, whereas RMS begins missing deadlines above 89% utilization on non-harmonic task sets.

![RTOS Deadline Misses Comparison](charts/rtos_deadline_misses.svg)

![RTOS Context Switches Scaling](charts/rtos_context_switches.svg)
