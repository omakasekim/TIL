import json
import math
import re
from enum import Enum
from typing import Dict, List, Optional, Set

class SemanticType(Enum):
    BOOLEAN = "BOOLEAN"
    INTEGER = "INTEGER"
    PORT = "PORT"
    FLOAT = "FLOAT"
    URL = "URL"
    IPV4 = "IPV4"
    EMAIL = "EMAIL"
    HIGH_ENTROPY_TOKEN = "HIGH_ENTROPY_TOKEN"
    JSON = "JSON"
    STRING = "STRING"

class TypeLattice:
    """
    Formal type inference lattice for environment configuration variables.
    Determines fine-grained semantic signatures and cryptographic entropy metrics.
    """
    BOOL_REGEX = re.compile(r"^(true|false|1|0|yes|no|on|off)$", re.IGNORECASE)
    INT_REGEX = re.compile(r"^[+-]?[0-9]+$")
    FLOAT_REGEX = re.compile(r"^[+-]?[0-9]+\.[0-9]+$")
    URL_REGEX = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://\S+$")
    OCTET = r"(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])"
    IPV4_REGEX = re.compile(rf"^({OCTET}\.){{3}}{OCTET}(/(3[0-2]|[12]?[0-9]))?$")
    EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

    @staticmethod
    def shannon_entropy(s: str) -> float:
        if not s:
            return 0.0
        counts: Dict[str, int] = {}
        for c in s:
            counts[c] = counts.get(c, 0) + 1
        n = len(s)
        return -sum((cnt / n) * math.log2(cnt / n) for cnt in counts.values())

    @staticmethod
    def is_json_container(s: str) -> bool:
        if s[:1] not in ("{", "["):
            return False
        try:
            json.loads(s)
        except (ValueError, RecursionError):
            return False
        return True

    @classmethod
    def accepts(cls, template_value: str, target_value: str) -> bool:
        """
        True if target_value fits the type that template_value suggests.
        STRING is the top of the lattice and accepts anything; FLOAT accepts
        whole numbers, and INTEGER and PORT accept each other. A template value
        of 0 or 1 may mean a flag or a number, so it accepts both.
        """
        expected = cls.infer(template_value)
        actual = cls.infer(target_value)
        if expected == actual or expected == SemanticType.STRING:
            return True
        whole = actual in (SemanticType.INTEGER, SemanticType.PORT) or target_value.strip() in ("0", "1")
        if expected in (SemanticType.INTEGER, SemanticType.PORT, SemanticType.FLOAT):
            return whole
        if expected == SemanticType.BOOLEAN and template_value.strip() in ("0", "1"):
            return whole or actual == SemanticType.FLOAT
        return False

    @classmethod
    def infer(cls, val: str) -> SemanticType:
        v = val.strip()
        if not v:
            return SemanticType.STRING
        if cls.BOOL_REGEX.match(v):
            return SemanticType.BOOLEAN
        if cls.INT_REGEX.match(v):
            num = int(v)
            if 1 <= num <= 65535:
                return SemanticType.PORT
            return SemanticType.INTEGER
        if cls.FLOAT_REGEX.match(v):
            return SemanticType.FLOAT
        if cls.URL_REGEX.match(v):
            return SemanticType.URL
        if cls.IPV4_REGEX.match(v):
            return SemanticType.IPV4
        if cls.EMAIL_REGEX.match(v):
            return SemanticType.EMAIL
        if cls.is_json_container(v):
            return SemanticType.JSON
        if len(v) >= 16 and not re.search(r"\s", v) and cls.shannon_entropy(v) >= 3.7:
            return SemanticType.HIGH_ENTROPY_TOKEN
        return SemanticType.STRING
