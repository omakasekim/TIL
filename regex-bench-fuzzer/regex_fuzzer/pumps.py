"""Derives attack strings (prefix, repeated part, suffix) from a parsed regular expression."""
import re
import warnings
from typing import Dict, List, Tuple

try:
    from re import _parser as sre_parse  # Python 3.11 and later
except ImportError:
    import sre_parse

MAX_REPEATS = 12
MAX_ALPHABET = 16
MAX_REJECTED = 3
MAX_SAMPLE = 4096
SUFFIXES = ("!", "\x00", "\n!")

_CATEGORY_SAMPLES = {
    "CATEGORY_DIGIT": "0", "CATEGORY_NOT_DIGIT": "a",
    "CATEGORY_SPACE": " ", "CATEGORY_NOT_SPACE": "a",
    "CATEGORY_WORD": "a", "CATEGORY_NOT_WORD": "-",
}


class _Walker:
    def __init__(self) -> None:
        self.repeats: List[Tuple[str, str]] = []  # (text before the repeat, one iteration)
        self.alphabet: Dict[str, None] = {}
        self.rejected: Dict[str, None] = {}  # characters that negated classes do not accept
        self.groups: Dict[int, str] = {}

    def _note(self, char: str) -> str:
        self.alphabet.setdefault(char)
        return char

    def _set_members(self, items) -> List[str]:
        """A few characters that a character class accepts."""
        members: List[str] = []
        negated = False
        for op, arg in items:
            name = str(op)
            if name == "NEGATE":
                negated = True
            elif name == "LITERAL":
                members.append(self._note(chr(arg)))
            elif name == "RANGE":
                members.append(self._note(chr(arg[0])))
            elif name == "CATEGORY":
                members.append(self._note(_CATEGORY_SAMPLES.get(str(arg), "a")))
        if negated:
            self.rejected.update(dict.fromkeys(members))
            return [c for c in "a0 -Z~" if c not in members][:1] or ["a"]
        return members or ["a"]

    def sample(self, tree, before: str) -> str:
        """Returns one text that tree matches (ignoring look-arounds) and records its repeats."""
        text = ""
        for op, arg in tree:
            name = str(op)
            here = before + text
            if name == "LITERAL":
                text += self._note(chr(arg))
            elif name == "NOT_LITERAL":
                self.rejected.setdefault(self._note(chr(arg)))
                text += "a" if arg != ord("a") else "b"
            elif name == "ANY":
                text += "a"
            elif name == "IN":
                text += self._set_members(arg)[0]
            elif name == "BRANCH":
                text += [self.sample(branch, here) for branch in arg[1]][0]
            elif name == "SUBPATTERN":
                inner = self.sample(arg[-1], here)
                if arg[0] is not None:
                    self.groups[arg[0]] = inner
                text += inner
            elif name == "ATOMIC_GROUP":
                text += self.sample(arg, here)
            elif name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
                low, high, body = arg
                once = self.sample(body, here)
                if high > 1:
                    self.repeats.append((here, once))
                    for inner_op, inner_arg in body:
                        if str(inner_op) == "SUBPATTERN" and len(inner_arg[-1]) == 1:
                            inner_op, inner_arg = inner_arg[-1][0]
                        if str(inner_op) == "BRANCH":
                            self.repeats.extend((here, self.sample(b, here)) for b in inner_arg[1])
                text += once * min(low, max(1, MAX_SAMPLE // max(1, len(once))))
            elif name in ("ASSERT", "ASSERT_NOT"):
                self.sample(arg[1], here)
            elif name == "GROUPREF":
                text += self.groups.get(arg, "")
        return text


def attack_parts(pattern: str) -> Tuple[List[Tuple[str, str]], List[str]]:
    """
    (prefix, pump) pairs, those read off the pattern's own repeats first, and
    the suffixes that should make a match fail at the very end.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = sre_parse.parse(pattern)
    walker = _Walker()
    walker.sample(tree, "")
    repeats = list(dict.fromkeys(walker.repeats))[:MAX_REPEATS]
    alphabet = list(dict.fromkeys(list(walker.alphabet)[:MAX_ALPHABET] + ["a", "0", " "]))
    pairs = [(before, once) for before, once in repeats if once]
    for before in dict.fromkeys([b for b, _ in repeats]):
        pairs.extend((before, char) for char in alphabet)
        if before:
            # Many possible starting points for one search, such as "<!--<!--<!--".
            pairs.append(("", before))
    suffixes = list(SUFFIXES) + list(walker.rejected)[:MAX_REJECTED]
    return list(dict.fromkeys(pairs)), list(dict.fromkeys(suffixes))


def check_pattern(pattern: str) -> None:
    """Raises re.error when the pattern is not valid."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        re.compile(pattern)
