#!/usr/bin/env python3
"""Year 4 Module 12: NLP — Byte-Pair Encoding (BPE) Tokenizer & Okapi BM25 Ranking.

Implements from scratch (pure Python stdlib):
1. Byte-Pair Encoding (BPE) subword tokenizer over characters: learns frequent
   adjacent symbol merges from a training corpus and encodes text into subword
   tokens that decode back to exactly the same text, case and spacing included.
2. Okapi BM25 retrieval scorer (with TF saturation k1=1.5 and document-length
   normalization b=0.75) vs. raw TF-IDF sums and TF-IDF cosine similarity on a
   technical corpus, evaluated via Mean Reciprocal Rank (MRR) and Precision@1.
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


class BPETokenizer:
    """Subword Byte-Pair Encoding tokenizer with lossless encode/decode."""

    EOW = "</w>"

    def __init__(self) -> None:
        self.merges: List[Tuple[str, str]] = []
        self.merge_ranks: Dict[Tuple[str, str], int] = {}

    def train(self, texts: List[str], num_merges: int = 80) -> None:
        word_freqs: Counter[Tuple[str, ...]] = Counter()
        for txt in texts:
            for word in txt.split():
                word_freqs[tuple(list(word) + [self.EOW])] += 1

        self.merges = []
        for _ in range(num_merges):
            pair_counts: Counter[Tuple[str, str]] = Counter()
            for sym_tuple, freq in word_freqs.items():
                for i in range(len(sym_tuple) - 1):
                    pair_counts[(sym_tuple[i], sym_tuple[i + 1])] += freq
            if not pair_counts:
                break
            best_pair, best_freq = max(pair_counts.items(), key=lambda kv: (kv[1], kv[0]))
            if best_freq < 2:
                break
            self.merges.append(best_pair)
            merged_sym = best_pair[0] + best_pair[1]
            new_word_freqs: Counter[Tuple[str, ...]] = Counter()
            for sym_tuple, freq in word_freqs.items():
                out: List[str] = []
                i = 0
                while i < len(sym_tuple):
                    if i + 1 < len(sym_tuple) and (sym_tuple[i], sym_tuple[i + 1]) == best_pair:
                        out.append(merged_sym)
                        i += 2
                    else:
                        out.append(sym_tuple[i])
                        i += 1
                new_word_freqs[tuple(out)] += freq
            word_freqs = new_word_freqs

        self.merge_ranks = {pair: idx for idx, pair in enumerate(self.merges)}

    def encode_word(self, word: str) -> List[str]:
        syms = list(word) + [self.EOW]
        while len(syms) > 1:
            pairs = [(syms[i], syms[i + 1]) for i in range(len(syms) - 1)]
            ranked = [(self.merge_ranks[p], p) for p in pairs if p in self.merge_ranks]
            if not ranked:
                break
            _, best_pair = min(ranked)
            merged = best_pair[0] + best_pair[1]
            out: List[str] = []
            i = 0
            while i < len(syms):
                if i + 1 < len(syms) and (syms[i], syms[i + 1]) == best_pair:
                    out.append(merged)
                    i += 2
                else:
                    out.append(syms[i])
                    i += 1
            syms = out
        return syms

    def encode(self, text: str) -> List[str]:
        """Encode text; spaces separate words, every other character is kept inside them."""
        if self.EOW in text:
            raise ValueError(f"Text must not contain the reserved end-of-word marker {self.EOW!r}")
        tokens: List[str] = []
        for w in text.split(" "):
            tokens.extend(self.encode_word(w))
        return tokens

    def decode(self, tokens: List[str]) -> str:
        return " ".join("".join(tokens).split(self.EOW)[:-1])


def _tokenize_words(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class RetrievalEngine:
    """Okapi BM25, raw TF-IDF sum and TF-IDF cosine document ranker."""

    def __init__(self, docs: List[str], k1: float = 1.5, b: float = 0.75) -> None:
        self.docs = docs
        self.k1 = k1
        self.b = b
        self.tokenized = [_tokenize_words(d) for d in docs]
        self.N = len(docs)
        self.avgdl = sum(len(d) for d in self.tokenized) / max(self.N, 1)
        self.df: Counter[str] = Counter()
        self.tfs: List[Counter[str]] = []
        for toks in self.tokenized:
            tf = Counter(toks)
            self.tfs.append(tf)
            for term in tf:
                self.df[term] += 1

    def rank_bm25(self, query: str) -> List[Tuple[int, float]]:
        q_terms = _tokenize_words(query)
        scores: List[Tuple[int, float]] = []
        for idx, tf in enumerate(self.tfs):
            dl = len(self.tokenized[idx])
            s = 0.0
            for t in q_terms:
                if t not in tf:
                    continue
                df = self.df[t]
                idf = math.log((self.N - df + 0.5) / (df + 0.5) + 1.0)
                f = tf[t]
                denom = f + self.k1 * (1.0 - self.b + self.b * (dl / self.avgdl))
                s += idf * (f * (self.k1 + 1.0)) / denom
            scores.append((idx, s))
        scores.sort(key=lambda x: (-x[1], x[0]))
        return scores

    def rank_raw_tfidf(self, query: str) -> List[Tuple[int, float]]:
        """Sum of tf * idf over the query terms: no saturation, no length normalization."""
        q_terms = _tokenize_words(query)
        scores = [
            (idx, sum(tf[t] * (math.log((self.N + 1.0) / (self.df[t] + 1.0)) + 1.0) for t in q_terms if t in tf))
            for idx, tf in enumerate(self.tfs)
        ]
        scores.sort(key=lambda x: (-x[1], x[0]))
        return scores

    def rank_tfidf(self, query: str) -> List[Tuple[int, float]]:
        q_tf = Counter(_tokenize_words(query))
        scores: List[Tuple[int, float]] = []
        for idx, tf in enumerate(self.tfs):
            dot = 0.0
            d_norm_sq = 0.0
            q_norm_sq = 0.0
            for t, c in tf.items():
                idf = math.log((self.N + 1.0) / (self.df[t] + 1.0)) + 1.0
                w = c * idf
                d_norm_sq += w * w
                if t in q_tf:
                    dot += w * (q_tf[t] * idf)
            for t, c in q_tf.items():
                idf = math.log((self.N + 1.0) / (self.df.get(t, 0) + 1.0)) + 1.0
                qw = c * idf
                q_norm_sq += qw * qw
            cos = dot / max(math.sqrt(d_norm_sq) * math.sqrt(q_norm_sq), 1e-12)
            scores.append((idx, cos))
        scores.sort(key=lambda x: (-x[1], x[0]))
        return scores


CORPUS = [
    "compiler register allocation graph coloring linear scan interference liveness spill",
    "garbage collection mark sweep generational nursery write barrier remembered set pause",
    "distributed rpc circuit breaker exponential backoff jitter retry storm timeout",
    "database query optimizer system r dynamic programming join ordering hash join",
    "database recovery aries write ahead logging wal checkpoint redo undo clr acid",
    "linux kernel io uring epoll submission queue completion ring buffer zero syscall",
    "network security tls handshake diffie hellman hkdf key schedule downgrade sentinel",
    "web security content security policy csp nonce csrf samesite ssrf dns rebinding",
    "parallel computing amdahl law gustafson scaling mapreduce combiner shuffle",
    "machine learning gradient descent momentum rmsprop adam adaptive optimization",
    # Long noisy filler document repeating a single keyword to test BM25 length & TF saturation
    "register register register register register register register register filler text " * 8,
]

QUERIES = [
    ("register allocation graph coloring", 0),
    ("generational garbage collection write barrier", 1),
    ("circuit breaker exponential backoff", 2),
    ("aries write ahead logging recovery", 4),
    ("io uring submission queue ring", 5),
    ("tls handshake hkdf key schedule", 6),
]


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    merge_counts = [0, 20, 40, 60, 80, 100]  # no pair occurs twice after 100 merges
    sample_text = " ".join(CORPUS[:10])
    word_count = len(sample_text.split())
    tok_counts: List[float] = []
    tokens_per_word: List[float] = []

    for m in merge_counts:
        bpe = BPETokenizer()
        bpe.train(CORPUS[:10], num_merges=m)
        assert len(bpe.merges) == m
        encoded = bpe.encode(sample_text)
        assert bpe.decode(encoded) == sample_text
        tok_counts.append(float(len(encoded)))
        tokens_per_word.append(round(len(encoded) / word_count, 2))

    line_chart(
        title="BPE Subword Compression: Tokens per Word vs. Learned Merge Rules",
        subtitle="Trained on technical CS corpus; lossless round-trip encode/decode verified at every budget",
        x_labels=[f"{m} merges" for m in merge_counts],
        series=[("Avg Subword Tokens / Word", tokens_per_word)],
        y_label="Tokens per Word (lower = higher compression)",
        out_path=out_dir / "bpe_compression_curve.svg",
    )

    eng = RetrievalEngine(CORPUS)

    def evaluate(ranker: Callable[[str], List[Tuple[int, float]]]) -> Tuple[float, float]:
        """Return (MRR, Precision@1 in percent) over QUERIES."""
        ranks = [[d for d, _ in ranker(q)].index(target) + 1 for q, target in QUERIES]
        mrr = round(sum(1.0 / r for r in ranks) / len(ranks), 4)
        return mrr, round(sum(r == 1 for r in ranks) / len(ranks) * 100.0, 1)

    bm25_mrr, bm25_p1 = evaluate(eng.rank_bm25)
    raw_mrr, raw_p1 = evaluate(eng.rank_raw_tfidf)
    tfidf_mrr, tfidf_p1 = evaluate(eng.rank_tfidf)

    grouped_bar_chart(
        title="Retrieval Quality: Okapi BM25 vs. TF-IDF Cosine vs. Raw TF-IDF (With Spam Doc)",
        subtitle="Raw TF-IDF ranks the keyword-stuffed document first for one query; both length-normalized scores do not",
        categories=["MRR (x100)", "Precision@1 (%)"],
        series=[
            ("Okapi BM25", [round(bm25_mrr * 100, 1), bm25_p1]),
            ("TF-IDF Cosine", [round(tfidf_mrr * 100, 1), tfidf_p1]),
            ("Raw TF-IDF Sum", [round(raw_mrr * 100, 1), raw_p1]),
        ],
        y_label="Score (higher is better)",
        out_path=out_dir / "bm25_vs_tfidf_retrieval.svg",
    )

    return {
        "bpe": {"merges": merge_counts, "total_tokens": tok_counts, "tokens_per_word": tokens_per_word},
        "retrieval": {
            "bm25_mrr": bm25_mrr,
            "tfidf_mrr": tfidf_mrr,
            "raw_tfidf_mrr": raw_mrr,
            "bm25_p1_pct": bm25_p1,
            "tfidf_p1_pct": tfidf_p1,
            "raw_tfidf_p1_pct": raw_p1,
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
