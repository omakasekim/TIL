# log-anomaly-detector

Sliding-window event rate and error-spike anomaly detector for server logs.

## Overview

Sudden surges or drops in application event volumes frequently indicate security intrusions, denial of service attacks, or upstream service failures. `log-anomaly-detector` implements statistical sliding-window evaluation, computing rolling z-scores across discrete time buckets to flag anomalous behavior.

## Mathematical Formulation

For a sequence of event counts $X = [x_1, x_2, \dots, x_n]$, the z-score $Z_i$ for window $i$ is defined as:

$$Z_i = \frac{x_i - \mu_i}{\max(\sigma_i, 1)}$$

Where $\mu_i$ and $\sigma_i$ are the mean and the population standard deviation of the 30 windows before window $i$ (fewer at the start, at least 5). A window is marked anomalous when $|Z_i| \ge \tau$ (default threshold $\tau = 2.5$).

The scored window is left out of its own baseline. If it were included, $|Z_i|$ could not exceed $\sqrt{n-1}$, and a spike among 7 windows could never reach 2.5. A spike does stay in the baseline of the windows after it, so a second, similar spike within the next 30 windows scores much lower.

## Features

- Statistical Z-Score Detection: Pinpoints surges and drops across discrete time intervals.
- Configurable Sensitivity: Adjustable threshold and baseline length for tuning false positive rates.
- Control Charts: `analyze_stream` runs an EWMA control chart and a Page-Hinkley (CUSUM) change detector over the same counts.
- Log Templates: `extract_template` replaces IPv4 addresses, hexadecimal values and numbers by placeholders, so that equal messages can be counted.
- Zero Dependencies: Pure standard-library Python math implementation.

## Installation

```bash
git clone https://gitlab.com/jk9576/log-anomaly-detector.git
cd log-anomaly-detector
pip install -e .
```

## CLI Usage

```bash
log-anomaly 12 15 14 13 16 14 15 280 14 13
```

Sample Output:

```
Window 0    Count: 12     Z-Score:    n/a
Window 1    Count: 15     Z-Score:    n/a
Window 2    Count: 14     Z-Score:    n/a
Window 3    Count: 13     Z-Score:    n/a
Window 4    Count: 16     Z-Score:    n/a
Window 5    Count: 14     Z-Score:   0.00
Window 6    Count: 15     Z-Score:   0.77
Window 7    Count: 280    Z-Score: 213.47 [!] ANOMALY
Window 8    Count: 14     Z-Score:  -0.38
Window 9    Count: 13     Z-Score:  -0.37
```

Use `--threshold` and `--window` to change $\tau$ and the baseline length. The same command works as `python3 -m log_anomaly.cli ...` from the project directory.

## Python API Usage

```python
from log_anomaly.detector import LogAnomalyDetector

detector = LogAnomalyDetector(z_threshold=2.5)
data = [100, 105, 98, 102, 101, 850, 99]
windows = detector.evaluate_counts(data)

anomalies = [w for w in windows if w.is_anomaly]
print(f"Discovered {len(anomalies)} anomalous windows.")  # Discovered 1 anomalous windows.
```

## Running Tests

```bash
python3 -W error -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
