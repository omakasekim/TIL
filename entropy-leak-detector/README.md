# entropy-leak-detector

Multi-Metric Information-Theoretic Secret Scanner (Shannon, Character Bigrams, Rényi, Kolmogorov Approximation).

## Overview

Standard regex filters struggle to distinguish high-entropy cryptographic keys from legitimate code tokens (e.g., camelCase identifiers). `entropy-leak-detector` measures each token of 16 or more characters. Two metrics decide whether it is reported:
1. Shannon Entropy ($H$): Quantifies expected information content.
2. Bigram Perplexity: How unlikely the token's letter pairs are in common English and programming words. Identifiers and paths made of words score low and are left out.

Two more are computed for each finding, to help with review through the Python API:

3. Rényi Collision Entropy ($H_2$): Evaluates collision resistance and probability mass concentration.
4. Compression Ratio: Uses DEFLATE algorithmic compressibility as an empirical proxy for Kolmogorov complexity.

Entropy cannot tell a hexadecimal key from a harmless hash such as a Git commit ID, so both are reported.

## Mathematical Formulation

### 1. Decision Rule
A token is reported when its entropy reaches the threshold for its alphabet and its perplexity is at least 18:

| Token | Threshold (bits per character) | Perplexity filter |
| :--- | :--- | :--- |
| Mixed case, digits, symbols | $3.8$ | yes |
| Digits and letters of one case | $3.8 \cdot \log_2(36) / 6 \approx 3.27$ | yes |
| Hexadecimal (digits and `a` to `f`) | $3.8 \cdot 4 / 6 \approx 2.53$ | no |

The scaling is needed because $H \le \log_2 k$ for an alphabet of $k$ characters: a hexadecimal key never exceeds 4 bits. The perplexity is $2^{-\frac{1}{n} \sum \log_2 P(b \mid a)}$ over the token's $n$ character transitions, where $P$ comes from the 784 words in `entropy_detector/vocabulary.py`.

Share of 5,000 random tokens reported at the default settings:

| Length | 16 | 20 | 24 | 32 or more |
| :--- | ---: | ---: | ---: | ---: |
| Hexadecimal | 99.6% | 100.0% | 100.0% | 100.0% |
| Lower case and digits | 95.7% | 99.6% | 100.0% | 100.0% |
| Base64 | 44.9% | 93.0% | 99.6% | 100.0% |

Short mixed tokens are the weak spot: use `--threshold 3.5` to catch more of them, at the cost of more false alarms. Of the 5,403 distinct identifiers with 16 or more characters in the Python 3.12 standard library used for the check, 101 (1.9%) were reported.

### 2. Rényi Entropy
Generalized entropy of order $\alpha \ge 0$:

$$H_\alpha(X) = \frac{1}{1 - \alpha} \log_2 \left( \sum_{i=1}^{n} p_i^\alpha \right)$$

For $\alpha = 2$, Rényi entropy yields collision entropy $H_2(X) = -\log_2 \sum p_i^2$, providing a stricter lower bound than Shannon entropy.

### 3. Algorithmic Information Proxy
Let $C(x)$ denote the DEFLATE compressed size of string $x$. The compressibility ratio:

$$R(x) = \frac{C(x)}{|x|}$$

Short random tokens have $R(x) > 1$ because of the compression header (1.16 to 1.25 for 32 hexadecimal digits). For long ones $R$ falls towards $\log_2(k) / 8$: about 0.56 for 1,000 hexadecimal digits and 0.78 for 1,000 Base64 characters. Repetitive text stays far lower: `ABCDEF` repeated 50 times has $R = 0.06$.

## Installation

```bash
git clone https://gitlab.com/jk9576/entropy-leak-detector.git
cd entropy-leak-detector
pip install -e .
```

## CLI Usage

```bash
entropy-detect src config.yaml --threshold 3.8
```

Each finding is one line:

```
config.yaml:12: entropy 4.66, perplexity 34: wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY
```

The token is printed in full, so keep the output out of public build logs. Folders are searched recursively, without `.git`, `.hg`, `.svn` and binary files (those with a NUL byte near the start). Text is read as UTF-8, or as UTF-16 if it starts with a byte order mark. `--word-perplexity 0` turns the word filter off.

| Exit status | Meaning |
| :--- | :--- |
| 0 | nothing found |
| 1 | at least one token reported |
| 2 | a path could not be read (findings in the others are still printed), or a bad option |

## Python API Usage

```python
from entropy_detector.detector import EntropyScanner

scanner = EntropyScanner(threshold=3.8, min_length=16)
for finding in scanner.scan_text("key = 'wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY'"):
    print(finding.line_number, finding.token, finding.shannon_entropy, finding.renyi_entropy)
```

## Running Tests

```bash
python -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
