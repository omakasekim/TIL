# bloom-filter-cli

Space-efficient probabilistic set filter with binary persistence.

## Overview

A Bloom Filter is a space-efficient probabilistic data structure used to test whether an element is a member of a set. False positive matches are possible, but false negatives are impossible as long as you remove only items that were added. `bloom-filter-cli` provides an implementation supporting configurable false-positive boundaries and bytearray serialization.

## Mathematical Formulation

Given an expected capacity $n$ and desired false positive probability $p$, optimal bit array size $m$ and hash count $k$ are computed as:

$$m = -\frac{n \ln(p)}{(\ln 2)^2}, \quad k = \frac{m}{n} \ln 2$$

Multi-hashing is implemented using double-hashing (Kirsch-Mitzenmacher optimization):

$$g_i(x) = (h_1(x) + i \cdot h_2(x)) \pmod m$$

Where $h_1(x)$ is the first 64 bits of the item's SHA-256 digest and $h_2(x)$ is the next 64 bits mapped into $[1, m-1]$, so the probe sequence never collapses onto a single counter. The hash count $k$ is rounded to the nearest integer.

## Features

- Optimal Parameter Derivation: Calculates minimal bit allocation based on capacity and target error rate.
- Kirsch-Mitzenmacher Double-Hashing: Derives $k$ independent hash functions without computing $k$ separate digests.
- Counting Filter: 4-bit counters (saturating at 15) allow removal as well as insertion. Removing an item that was never added, but tests as present by chance, lowers counters of other items and can make those test as absent.
- Binary Persistence: Checksummed file format with atomic saves; corrupt or malformed files are rejected. The checksum (CRC-32) finds accidental damage and does not prove who wrote a file.
- Merging and Cardinality Estimates: Union of compatible filters and a Swamidass-Baldi estimate of distinct items.
- Zero Dependencies: Pure Python standard library implementation.

## Installation

```bash
git clone https://gitlab.com/jk9576/bloom-filter-cli.git
cd bloom-filter-cli
pip install -e .
```

## CLI Usage

```bash
bloom-filter demo
```

Every subcommand below can also be run as `python3 -m bloom_filter.cli ...` from the project directory.

```bash
bloom-filter create users.cbf --capacity 100000 --fp-rate 0.001
# created users.cbf: 1437759 counters, 10 hashes, 718880 bytes
bloom-filter add users.cbf alice bob carol
printf 'dave\nerin\n' | bloom-filter add users.cbf --stdin
bloom-filter check users.cbf alice mallory
# maybe   alice
# absent  mallory          (exit status 1 because one item is absent)
bloom-filter remove users.cbf bob
bloom-filter stats users.cbf --json
bloom-filter merge all.cbf users.cbf other.cbf
bloom-filter check all.cbf zed alice --json
```

| Command | Purpose | Exit status |
| :--- | :--- | :--- |
| `create FILE [--capacity N] [--fp-rate P] [--force]` | Create an empty filter file; refuses to overwrite without `--force` | 0, or 2 on error |
| `add FILE [ITEM ...] [--stdin]` | Add items (one per line with `--stdin`) | 0, or 2 on error |
| `check FILE [ITEM ...] [--stdin] [--json]` | Membership test | 0 if every item may be present, 1 if any is absent |
| `remove FILE [ITEM ...] [--stdin] [--json]` | Decrement counters for each item | 0 if every item tested as present, 1 otherwise |
| `stats FILE [--json]` | Parameters, fill ratio, saturated counters, cardinality estimate | 0 |
| `merge OUT IN IN... [--force]` | Union of filters with the same counter and hash count | 0, or 2 if incompatible |

`check` and `remove` print one line for each item given, in order; an item given twice to `remove` is removed twice. Corrupt, truncated or foreign files, invalid parameters and missing items all produce `error: ...` on stderr and exit status 2.

### File format

Big-endian header `CBF1 | version u8 | k u8 | reserved u16 | m u64 | capacity u64 | fp_rate f64 | count u64`, followed by `(m + 1) / 2` bytes of packed 4-bit counters and a CRC-32 of everything before it. Loading checks the magic, version, field ranges, exact length, checksum and the unused padding nibble.

## Python API Usage

```python
from bloom_filter.filter import BloomFilter

# Create filter for 100,000 items with 1% false positive rate
bf = BloomFilter(capacity=100000, false_positive_rate=0.01)

bf.add("user_session_9481")
bf.add("user_session_9482")

print(bf.contains("user_session_9481"))  # True
print(bf.contains("user_session_9999"))  # False

bf.save("sessions.cbf")
restored = BloomFilter.load("sessions.cbf")
print(restored.stats()["hash_functions"])  # 7
union = restored.merge(bf)                  # same capacity and rate, so compatible
```

`add`, `contains` and `remove` accept `str` (hashed as UTF-8) or `bytes`. Invalid constructor arguments raise `ValueError`; malformed serialized data raises `BloomFormatError` (a `ValueError` subclass).

## Running Tests

```bash
python3 -W error -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
