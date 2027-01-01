# Search Engines: Delta + VByte Compressed Inverted Index & Skip Pointers

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Full-text search engines (Lucene, Elasticsearch, Tantivy) store billions of sorted document IDs (`postings lists`) and intersect them at millisecond latency using two classic index structures:

1. **Delta + Variable-Byte (VByte) Compression:** Stores successive gaps (`d_i - d_{i-1}`) instead of raw 32-bit docIDs, encoding 7 data bits per byte with the MSB as a continuation flag. Dense postings lists have tiny gaps ($< 128$), compressing **4.0×** down to 1 byte per docID.
2. **Skip-Pointer Intersection:** Augments each sorted postings list of length $L$ with skip pointers spaced every $\lfloor \sqrt{L} \rfloor$ entries. During a conjunctive (`AND`) query between a frequent term and a rare term, skip pointers leap over entire non-matching blocks in at most $\approx 2\sqrt{L}$ steps per rare docID instead of scanning linearly.

```mermaid
flowchart LR
    Raw["Sorted DocIDs [12, 15, 21, ...]"] --> Delta["Delta Gaps [12, 3, 6, ...]"]
    Delta --> VByte["7-bit VByte Stream\n(up to 4.0x Compression)"]
    Raw --> Skip["Skip Pointers (stride = sqrt(L))"]
    Skip --> Inter["Boolean AND Intersection\n(3.08x Fewer Comparisons on Skewed Queries)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements lossless `vbyte_encode_gaps` / `vbyte_decode_gaps` and `SkipPostingsList` with `intersect_linear` vs. `intersect_with_skips`, benchmarking compression across list sizes `20K..200` (100K doc universe) and intersection comparisons across four selectivity skews.
- [`test_poc.py`](test_poc.py): Verifies exact VByte round-trip decoding, compression savings, exact intersection equivalence, and >3× comparison reduction on skewed queries.

```bash
uv run --python 3.12 python -W error Reports/search-engines-inverted-index-skip/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/search-engines-inverted-index-skip -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Delta + VByte Postings Compression (100K Doc Universe)

| Postings Length | Raw `int32` Size | Delta + VByte Size | Compression Ratio |
| :--- | ---: | ---: | ---: |
| 20,000 | 80,000 B | **20,000 B** | **4.00×** |
| 5,000 | 20,000 B | **5,006 B** | **4.00×** |
| 1,000 | 4,000 B | **1,287 B** | 3.11× |
| 200 | 800 B | **353 B** | 2.27× |

### 3.2 Boolean `AND` Intersection Comparisons (`20K ∩ Rare`)

| Query Skew | Matches | Linear Merge Comps | Skip-Pointer Comps | Speedup |
| :--- | ---: | ---: | ---: | ---: |
| `20K ∩ 5,000` | 1,029 | 23,964 | 24,154 | 0.99× |
| `20K ∩ 1,000` | 199 | 20,744 | 20,906 | 0.99× |
| `20K ∩ 200` | 42 | 19,812 | **15,505** | 1.28× |
| **`20K ∩ 50`** | 10 | 19,128 | **6,211** | **3.08×** |

A skip probe that overshoots is a comparison too, so at 4:1 and 20:1 skew, where no block can be skipped, the skip list costs slightly more than the plain merge. It pays off once the rare list is short enough that whole blocks of the dense list hold no match.

![VByte Index Compression](charts/vbyte_index_compression.svg)

![Skip Pointer Intersection Comparisons](charts/skip_pointer_intersection.svg)
