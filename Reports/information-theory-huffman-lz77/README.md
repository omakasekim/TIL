# Information Theory & Lossless Compression: Shannon Entropy, Huffman & LZ77

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Shannon's Source Coding Theorem establishes the empirical entropy $H(X) = -\sum_x p(x) \log_2 p(x)$ as the fundamental lower bound for symbol-by-symbol lossless coding. This module implements an empirical Shannon entropy estimator, a min-heap prefix-free Huffman encoder/decoder, and a sliding-window LZ77 compressor/decompressor, comparing achieved bits per symbol and compression ratios across skewed text, structured server logs, and uniform random bytes.

## Architecture

```mermaid
flowchart LR
    Data["Input Byte Stream"] --> Ent["Shannon Entropy H(X) Lower Bound"]
    Data --> Huff["Min-Heap Prefix-Free Huffman Coder"]
    Data --> LZ77["Sliding-Window LZ77 (offset, length, next)"]
    Huff --> DecodeH["Exact Lossless Decode Check"]
    LZ77 --> DecodeL["Exact Lossless Decode Check"]
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Bits per Symbol & Compression Ratio vs. Theoretical Entropy Limit

| Corpus | Shannon $H(X)$ (bits/sym) | Huffman (bits/sym) | LZ77 (bits/sym) | Huffman Ratio | LZ77 Ratio |
|---|---:|---:|---:|---:|---:|
| Skewed English | 4.586 | 4.623 | 0.873 | 1.73x | 9.16x |
| Structured Logs | 4.477 | 4.500 | 0.912 | 1.78x | 8.77x |
| Uniform Random | 7.908 | 7.939 | 9.000 | 1.01x | 0.89x |

Huffman figures count the code bits only. A real file also needs the code table, which for 2,000 random bytes would take far more than the 1% shown as saved.

## Visualizations

![Bits per Symbol: Shannon Entropy vs. Huffman vs. LZ77](charts/entropy_huffman_lz77_bps.svg)

![Lossless Compression Ratio](charts/compression_ratios.svg)

## Key Takeaways

- **Huffman Coding** operates within `0.04 bits/symbol` of the 0th-order Shannon entropy $H(X)$ across all three corpora (`4.623` vs. `4.586`, `4.500` vs. `4.477`, `7.939` vs. `7.908`).
- **LZ77** exploits multi-byte inter-symbol redundancy via sliding-window back-references, compressing repeated structured logs to `0.912 bits/symbol` (`8.77x`) — far below 0th-order $H(X)$.
- **Uniform Random Data** sits near `8.0 bits/symbol` and cannot be compressed losslessly (LZ77 incurs slight literal-flag expansion to `9.0 bits/symbol`), illustrating the pigeonhole principle of lossless coding.

## Verification

```bash
python3 Reports/information-theory-huffman-lz77/poc.py
python3 -m unittest discover -s Reports/information-theory-huffman-lz77 -p "test_*.py"
```
