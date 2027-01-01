import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from .types import SemanticType, TypeLattice

@dataclass
class TypeMismatch:
    variable: str
    expected_type: SemanticType
    actual_type: SemanticType
    actual_value_sample: str

@dataclass
class DriftReport:
    missing_in_target: List[str]
    undocumented_in_target: List[str]
    empty_in_target: List[str]
    type_mismatches: List[TypeMismatch]
    dependency_violations: List[str]

class EnvDriftChecker:
    """
    Audits environment variables against reference templates using
    semantic type lattices and cross-variable dependency constraints.
    """
    ENV_VAR_REGEX = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_.-]*)\s*=(.*)$", re.DOTALL)
    COMMENT_REGEX = re.compile(r"\s#.*$", re.DOTALL)
    # A quoted value may span lines and be followed by a comment. Inside double
    # quotes a backslash escapes the next character.
    QUOTED_REGEX = re.compile(
        r"""\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)')[^\S\n]*(?:\s\#[^\n]*)?(?=\n|$)""", re.DOTALL)

    @classmethod
    def parse_env_file(cls, path: Path) -> Dict[str, str]:
        """
        Reads KEY=value lines, with or without 'export'. A '#' after a space
        starts a comment unless it is inside quotes. The text is UTF-8, or
        UTF-16 if it starts with a byte order mark. Raises OSError if the file
        cannot be read.
        """
        data = path.read_bytes()
        encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
        text = data.decode(encoding, errors="replace").replace("\r\n", "\n")
        vars_dict = {}
        pos = 0
        while pos < len(text):
            end = text.find("\n", pos)
            if end < 0:
                end = len(text)
            m = cls.ENV_VAR_REGEX.match(text[pos:end])
            if m:
                quoted = cls.QUOTED_REGEX.match(text, pos + m.start(2))
                if quoted:
                    val = quoted.group(1) if quoted.group(1) is not None else quoted.group(2)
                    end = quoted.end()
                else:
                    val = cls.COMMENT_REGEX.sub("", m.group(2)).strip()
                vars_dict[m.group(1)] = val
            pos = end + 1
        return vars_dict

    @classmethod
    def compare(
        cls,
        template_path: Path,
        target_path: Path,
        dependencies: Optional[Dict[str, List[str]]] = None,
    ) -> DriftReport:
        tpl = cls.parse_env_file(template_path)
        tgt = cls.parse_env_file(target_path)

        tpl_keys = set(tpl.keys())
        tgt_keys = set(tgt.keys())

        missing = sorted(list(tpl_keys - tgt_keys))
        undocumented = sorted(list(tgt_keys - tpl_keys))
        empty = sorted([k for k, v in tgt.items() if not v and k in tpl_keys])

        # Type lattice verification
        mismatches: List[TypeMismatch] = []
        for k in sorted(tpl_keys & tgt_keys):
            tpl_val = tpl[k]
            tgt_val = tgt[k]
            if tpl_val and tgt_val:
                if not TypeLattice.accepts(tpl_val, tgt_val):
                    mismatches.append(
                        TypeMismatch(k, TypeLattice.infer(tpl_val), TypeLattice.infer(tgt_val), tgt_val))

        # Relational dependency check: if key X is truthy or present, keys [Y, Z] must be present
        dep_violations: List[str] = []
        if dependencies:
            for trigger, required_list in dependencies.items():
                if trigger in tgt and tgt[trigger].lower() in ("true", "1", "yes", "on"):
                    for req in required_list:
                        if req not in tgt or not tgt[req]:
                            dep_violations.append(f"Flag '{trigger}' is active, but required dependency '{req}' is missing.")

        return DriftReport(
            missing_in_target=missing,
            undocumented_in_target=undocumented,
            empty_in_target=empty,
            type_mismatches=mismatches,
            dependency_violations=dep_violations,
        )
