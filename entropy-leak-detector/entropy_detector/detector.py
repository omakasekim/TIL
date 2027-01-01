import math
import re
import zlib
from collections import Counter
from dataclasses import dataclass
from string import ascii_lowercase
from typing import Dict, List

from .vocabulary import WORDS


@dataclass
class SecretCandidate:
    token: str
    shannon_entropy: float
    renyi_entropy: float
    compression_ratio: float
    markov_perplexity: float
    line_number: int
    context: str


class EntropyScanner:
    """
    Reports tokens whose Shannon entropy reaches a threshold, unless they read
    like words.

    threshold is in bits per character for mixed tokens (upper and lower case,
    digits, symbols: 64 characters, 6 bits). A hexadecimal token can never carry
    more than 4 bits per character, nor one of digits and letters in a single
    case more than log2(36), so for those the threshold is scaled by the same ratio.

    A token with a character perplexity under word_perplexity is taken for an
    identifier or a path and left out; 0 turns this filter off. Hexadecimal
    tokens are never left out.
    """
    TOKEN_REGEX = re.compile(r"[A-Za-z0-9+/_-]+={0,2}")
    HEX_REGEX = re.compile(r"(?=.*[a-fA-F])(?=.*[0-9])(?:[0-9a-f]+|[0-9A-F]+)")
    SINGLE_CASE_REGEX = re.compile(r"(?=.*[a-zA-Z])(?=.*[0-9])(?:[0-9a-z]+|[0-9A-Z]+)")
    CAMEL_REGEX = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
    BOUNDARY = "#"

    def __init__(self, threshold: float = 3.8, min_length: int = 16, word_perplexity: float = 18.0):
        self.threshold = threshold
        self.min_length = min_length
        self.word_perplexity = word_perplexity
        # Bigram log-probabilities of the vocabulary
        self.bigram_weights = self._init_bigram_model()

    @staticmethod
    def calculate_shannon_entropy(data: str) -> float:
        if not data:
            return 0.0
        frequencies: Dict[str, int] = {}
        for char in data:
            frequencies[char] = frequencies.get(char, 0) + 1
        n = len(data)
        return -sum((c / n) * math.log2(c / n) for c in frequencies.values())

    @staticmethod
    def calculate_renyi_entropy(data: str, alpha: float = 2.0) -> float:
        """
        Rényi entropy of order alpha: H_alpha(X) = 1/(1 - alpha) * log2(sum(p_i^alpha)).
        When alpha -> 2 (collision entropy), it penalizes uneven distributions more heavily.
        """
        if not data or alpha == 1.0:
            return EntropyScanner.calculate_shannon_entropy(data)
        frequencies: Dict[str, int] = {}
        for char in data:
            frequencies[char] = frequencies.get(char, 0) + 1
        n = len(data)
        sum_p_alpha = sum((c / n) ** alpha for c in frequencies.values())
        if sum_p_alpha <= 0:
            return 0.0
        return (1.0 / (1.0 - alpha)) * math.log2(sum_p_alpha)

    @staticmethod
    def calculate_normalized_compression_distance(data: str) -> float:
        """
        Approximation of Kolmogorov complexity via DEFLATE compression ratio:
        Ratio = len(deflate(data)) / len(data). High randomness strings resist compression.
        """
        if not data:
            return 0.0
        raw_bytes = data.encode("utf-8")
        compressed = zlib.compress(raw_bytes, level=9)
        # Ratio of compressed length to raw length
        return len(compressed) / max(1, len(raw_bytes))

    @classmethod
    def _init_bigram_model(cls) -> Dict[str, float]:
        """log2 P(next | current) over a to z and the word boundary '#', counted
        in the vocabulary with additive smoothing of 0.1."""
        pairs: Counter = Counter()
        for word in WORDS:
            marked = cls.BOUNDARY + word + cls.BOUNDARY
            pairs.update(map("".join, zip(marked, marked[1:])))
        alphabet = cls.BOUNDARY + ascii_lowercase
        weights = {}
        for a in alphabet:
            total = sum(pairs[a + b] for b in alphabet) + 0.1 * len(alphabet)
            for b in alphabet:
                weights[a + b] = math.log2((pairs[a + b] + 0.1) / total)
        return weights

    def calculate_markov_perplexity(self, data: str) -> float:
        """
        Perplexity of data under the bigram model of common words: 2 to the
        average number of bits per character transition. Identifiers made of
        words score low and random letters score high. CamelCase humps, digits
        and symbols count as word boundaries.
        """
        if not data:
            return 1.0
        split = self.CAMEL_REGEX.sub(self.BOUNDARY, data).lower()
        marked = self.BOUNDARY + re.sub(r"[^a-z]", self.BOUNDARY, split) + self.BOUNDARY
        bits = -sum(self.bigram_weights[a + b] for a, b in zip(marked, marked[1:]))
        return 2.0 ** (bits / (len(marked) - 1))

    def is_suspicious(self, token: str, shannon: float, perplexity: float) -> bool:
        """The decision rule described in the class docstring."""
        core = token.rstrip("=")
        if self.HEX_REGEX.fullmatch(core):
            return shannon >= self.threshold * 4 / 6
        threshold = self.threshold
        if self.SINGLE_CASE_REGEX.fullmatch(core):
            threshold *= math.log2(36) / 6
        return shannon >= threshold and perplexity >= self.word_perplexity

    def scan_text(self, text: str) -> List[SecretCandidate]:
        results = []
        for idx, line in enumerate(text.split("\n"), start=1):
            for m in self.TOKEN_REGEX.finditer(line):
                token = m.group(0)
                if len(token) < self.min_length:
                    continue
                shannon = self.calculate_shannon_entropy(token)
                perplexity = self.calculate_markov_perplexity(token)
                if self.is_suspicious(token, shannon, perplexity):
                    results.append(SecretCandidate(
                        token=token,
                        shannon_entropy=shannon,
                        renyi_entropy=self.calculate_renyi_entropy(token, alpha=2.0),
                        compression_ratio=self.calculate_normalized_compression_distance(token),
                        markov_perplexity=perplexity,
                        line_number=idx,
                        context=line.strip()
                    ))
        return results
