import re
from dataclasses import dataclass
from typing import List

# A command interpreter as the next command of a pipeline; "sha256sum" is not one.
INTERPRETER = (r"(?:sudo\s+(?:-\w+\s+)*|env\s+)?(?:/[\w./-]*/)?"
               r"(?:(?:ba|da|k|z)?sh|python[\d.]*|perl|ruby|node|php)(?![\w-])")
# An interpreter, eval or source that is given the output of a command.
RUNS_OUTPUT_OF = (r"(?:(?<![\w.-])(?:(?:ba|da|k|z)?sh|python[\d.]*|perl|ruby|node|php|eval|source)|(?:^|\s)\.)"
                  r"\s+(?:-\w+\s+)*(?:<<<\s*)?[\"']?(?:<\(|\$\(|`)\s*")


@dataclass
class ObfuscationFinding:
    pattern_type: str
    token: str
    description: str


class ShellObfuscationAnalyzer:
    """
    Syntactic analyzer identifying shell evasion and command obfuscation patterns:
    - Base64 payload decoding piped into shells
    - Hexadecimal / octal byte encodings ($'\\x41', \\0101)
    - Variable concatenation / IFS splitting tricks (${IFS}, $u$r$l)
    - Nested backtick and $( ) command substitution
    """

    PATTERNS = [
        ("BASE64_EXEC", re.compile(
            r"\bbase64\s[^\n;]{0,2000}?\|\s*" + INTERPRETER
            + r"|" + RUNS_OUTPUT_OF + r"[^\n;)`]{0,2000}?\bbase64\s+(?:-\w*d|--d)", re.IGNORECASE),
         "Base64 encoded string passed directly to a command interpreter"),
        ("HEX_OCTAL_ESCAPE", re.compile(
            r"\$'[^'\n]{0,200}?\\(?:x[0-9a-fA-F]{1,2}|[0-7]{2,3}|[uU][0-9a-fA-F]{2,8})"
            r"|(?:\\x[0-9a-fA-F]{2}|\\0?[0-7]{3}){2,}"),
         "Hexadecimal or octal escape sequence used to obfuscate binary execution"),
        ("IFS_OBFUSCATION", re.compile(r"\$\{IFS[^}\w][^}\n]{0,40}\}|\$\{IFS\}|\$IFS(?!\w)"),
         "Internal Field Separator manipulation used to bypass whitespace keyword filters"),
        ("CONCAT_VARIABLE_TRICK", re.compile(r"(?:\$\w+|\$\{\w+\}){3,}"),
         "Chained environment variable expansion used to reconstruct blocked command names"),
        ("NESTED_CMD_SUBSTITUTION", re.compile(r"\$\([^()`\n]*(?:\$\(|`)|`[^`\n]*\$\([^`\n]*`|`[^`\n\\]*\\`[^`\n]*`"),
         "Nested command substitution subshells concealing execution payloads"),
    ]

    @classmethod
    def analyze_command(cls, command_str: str) -> List[ObfuscationFinding]:
        findings: List[ObfuscationFinding] = []
        for ptype, regex, desc in cls.PATTERNS:
            for m in regex.finditer(command_str):
                findings.append(ObfuscationFinding(
                    pattern_type=ptype,
                    token=m.group(0),
                    description=desc,
                ))
        return findings
