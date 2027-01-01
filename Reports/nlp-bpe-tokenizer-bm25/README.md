# Natural Language Processing: Byte-Pair Encoding (BPE) & Okapi BM25 Retrieval

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Modern NLP and hybrid search pipelines rely on two foundational text algorithms:

1. **Byte-Pair Encoding (BPE):** Iteratively merges the most frequent adjacent symbol pair in a training corpus into a new subword token. BPE eliminates out-of-vocabulary (OOV) failures while compressing common roots/morphemes into single tokens with lossless round-trip decoding.
2. **Okapi BM25:** Improves upon raw TF-IDF by applying non-linear term-frequency saturation ($k_1 = 1.5$) and document-length normalization ($b = 0.75$), preventing long keyword-stuffed documents from dominating search rankings:
   $$\text{BM25}(D, Q) = \sum_{t \in Q} \text{IDF}(t) \cdot \frac{f(t, D)(k_1 + 1)}{f(t, D) + k_1\left(1 - b + b \frac{|D|}{\text{avgdl}}\right)}$$

```mermaid
flowchart LR
    Raw["Raw Corpus"] --> BPE["BPE Trainer\n(Iterative Pair Merges)"]
    BPE --> Tok["Subword Tokens\n(Lossless Decode)"]
    Raw --> Idx["Term Frequency & DF Index"]
    Idx --> BM25["Okapi BM25\n(TF Saturation + Length Norm)"]
    Idx --> TFIDF["TF-IDF Baselines\n(Cosine and Raw Sum)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements `BPETokenizer` (training, rank-ordered merge encoding, and lossless decoding) and `RetrievalEngine` (Okapi BM25, TF-IDF cosine and raw TF-IDF sums) on a technical CS corpus including a long keyword-stuffed spam document.
- [`test_poc.py`](test_poc.py): Verifies lossless BPE round-trip encoding/decoding with upper case, repeated spaces, tabs and newlines, subword compression, and BM25 resistance to keyword spam.

```bash
uv run --python 3.12 python -W error Reports/nlp-bpe-tokenizer-bm25/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/nlp-bpe-tokenizer-bm25 -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 BPE Subword Compression vs. Learned Merges

| Learned BPE Merges | Encoded Corpus Tokens | Avg Tokens / Word | Compression vs. Char-Level |
| :--- | ---: | ---: | ---: |
| 0 (Character-level) | 802 | 7.50 | 1.00× |
| 20 | 613 | 5.73 | 1.31× |
| 40 | 536 | 5.01 | 1.50× |
| 60 | 479 | 4.48 | 1.67× |
| 80 | 439 | 4.10 | 1.83× |
| **100** | **399** | **3.73** | **2.01×** |

Training stops at 100 merges on this small corpus: after that no pair of symbols occurs twice.

### 3.2 Retrieval Quality (6 Technical Queries, Corpus with Keyword-Stuffed Spam Doc)

| Ranking Model | Mean Reciprocal Rank (MRR) | Precision@1 |
| :--- | ---: | ---: |
| Okapi BM25 ($k_1=1.5, b=0.75$) | **1.0000** | **100.0%** |
| TF-IDF Cosine | 1.0000 | 100.0% |
| Raw TF-IDF Sum | 0.9167 | 83.3% |

Raw TF-IDF puts the keyword-stuffed document first for "register allocation graph coloring". BM25 and the cosine score both normalize for length and answer all six queries, so this corpus does not separate the two.

![BPE Compression Curve](charts/bpe_compression_curve.svg)

![BM25 vs TF-IDF Retrieval](charts/bm25_vs_tfidf_retrieval.svg)
