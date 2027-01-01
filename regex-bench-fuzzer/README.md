# regex-bench-fuzzer

Regular expression backtracking fuzzer and ReDoS vulnerability scanner.

## Overview

Regular Expression Denial of Service (ReDoS) occurs when an unanchored or nested regular expression experiences catastrophic polynomial or exponential backtracking when presented with adversarial input. `regex-bench-fuzzer` evaluates regular expressions against targeted repetition strings, measuring execution duration to flag vulnerable expressions.

## Features

- Catastrophic Backtracking Detection: Derives prefixes, repeated parts and mismatching suffixes from the pattern's own repeats to trigger worst-case backtracking.
- Growth Classes: Times searches at growing input lengths and tells linear, polynomial and exponential growth apart. `a+$` is polynomial with `search`, as every start position is tried.
- Execution Duration Benchmark: Measures search latency using high-resolution performance counters.
- Safe Threshold Interruption: Searches run in a child process that is killed at a configurable time limit, and such patterns are flagged.
- Zero Dependencies: Pure Python standard library implementation.

## Installation

```bash
git clone https://gitlab.com/jk9576/regex-bench-fuzzer.git
cd regex-bench-fuzzer
pip install -e .
```

## CLI Usage

```bash
regex-fuzz "(a+)+$"
```

Sample Output:

```
Pattern: (a+)+$
Catastrophic Backtracking Detected: True
Growth: O(2^N) Catastrophic Exponential Backtracking
Max Search Duration: 0.5000s (stopped at the time limit)
Attack String: '' + 'a' * 24 + '!'
```

The durations and the length in the attack string depend on the computer. Use `--timeout` to change the limit. An invalid pattern prints `error: ...` to stderr and exits with status 2.

A pattern that is not flagged is not proven safe: only the generated strings were tried. Look-arounds and conditional groups are ignored when they are built.

The same command works as `python3 -m regex_fuzzer.cli ...` from the project directory.

## Python API Usage

```python
from regex_fuzzer.fuzzer import ReDoSFuzzer

fuzzer = ReDoSFuzzer(timeout_threshold=0.5)
result = fuzzer.test_pattern(r"^([a-zA-Z0-9]+)*$")
if result.is_vulnerable:
    print(f"Warning: ReDoS vulnerability detected in pattern! Execution took {result.max_duration_sec:.2f}s")
    print(result.complexity.value, result.attack)  # attack: prefix, repeated part, suffix
```

## Running Tests

```bash
python3 -W error -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
