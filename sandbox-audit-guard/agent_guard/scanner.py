import json
import re
from typing import Any, Iterator, List, Optional, Tuple
from .rules import Finding, SecurityPolicy, Severity

MAX_JOINED = 100_000
# Colour and cursor sequences of terminal logs; "\x1b[32mcurl" is the word curl.
ANSI_SEQUENCE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _code_span(text: str) -> str:
    """Markdown code span that text with backticks cannot break out of."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if longest else ""
    return f"{fence}{pad}{text}{pad}{fence}"


class TranscriptScanner:
    """Scans agent transcripts and execution logs for security policy violations."""

    def __init__(self, policy: Optional[SecurityPolicy] = None):
        self.policy = policy if policy is not None else SecurityPolicy()

    @staticmethod
    def _logical_lines(text: str) -> Iterator[Tuple[int, str]]:
        """
        Yields (number of the first line, text), with commands that go on in the
        next line (after a backslash or a pipe) joined, as a shell reads them.
        """
        parts: List[str] = []
        first = size = 0
        for number, line in enumerate(re.split(r"\r\n|\r|\n", ANSI_SEQUENCE.sub("", text)), start=1):
            if not parts:
                first, size = number, 0
            size += len(line)
            bare = line.rstrip()
            goes_on = size < MAX_JOINED
            if goes_on and (len(line) - len(line.rstrip("\\"))) % 2 == 1:
                parts.append(line[:-1])
            elif goes_on and bare.endswith("|") and not bare.lstrip().startswith("|"):
                parts.append(line)  # a line that starts with a pipe as well is a table row
            else:
                yield first, "".join(parts) + line
                parts = []
        if parts:
            yield first, "".join(parts)

    @staticmethod
    def _snippet(line: str, start: int, end: int) -> str:
        """The match with some context; control characters are shown as escapes."""
        lead = len(line) - len(line.lstrip())
        snippet, start, end = line.strip(), max(0, start - lead), max(0, end - lead)
        if len(snippet) > 120:
            start = max(0, start - 30)
            end = min(len(snippet), end + 30, start + 400)
            snippet = ("..." if start > 0 else "") + snippet[start:end] + ("..." if end < len(snippet) else "")
        return "".join(c if c.isprintable() else c.encode("unicode_escape", "backslashreplace").decode("ascii")
                       for c in snippet)

    def scan_text(self, text: str) -> List[Finding]:
        findings: List[Finding] = []
        for line_number, line in self._logical_lines(text):
            for rule in self.policy.rules:
                for match in rule.pattern.finditer(line):
                    findings.append(
                        Finding(
                            rule_id=rule.rule_id,
                            severity=rule.severity,
                            title=rule.title,
                            description=rule.description,
                            snippet=self._snippet(line, match.start(), match.end()),
                            line_number=line_number,
                            recommendation=rule.recommendation,
                        )
                    )
        return findings

    def _scan_value(self, item: Any) -> List[Finding]:
        """Scans every string of a JSON value, after decoding, and argument lists as one command."""
        findings: List[Finding] = []
        stack = [item]
        while stack:
            value = stack.pop()
            if isinstance(value, str):
                findings.extend(self.scan_text(value))
            elif isinstance(value, dict):
                for key, entry in reversed(list(value.items())):
                    stack.extend((entry, key))
            elif isinstance(value, list):
                if len(value) > 1 and all(isinstance(v, str) for v in value):
                    parts = [f for v in value for f in self.scan_text(v)]
                    known = {f.rule_id for f in parts}
                    findings.extend(parts)
                    # ["bash", "-i"] only shows what it is when put together.
                    findings.extend(f for f in self.scan_text(" ".join(value)) if f.rule_id not in known)
                else:
                    stack.extend(reversed(value))
        return findings

    def scan_jsonl(self, jsonl_content: str) -> List[Finding]:
        """Scans one JSON value per line; a line that is not valid JSON is scanned as text."""
        findings: List[Finding] = []
        for line_idx, line in enumerate(jsonl_content.split("\n"), start=1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except (ValueError, RecursionError):
                line_findings = self.scan_text(line)
            else:
                line_findings = self._scan_value(item)
            for f in line_findings:
                f.line_number = line_idx
                findings.append(f)

        return findings

    @staticmethod
    def generate_markdown_report(findings: List[Finding], target_name: str = "Evaluation Transcript") -> str:
        lines = [
            f"# Security Audit Report: {target_name}",
            "",
            f"Total Findings: {len(findings)}",
            "",
        ]

        # Group by severity
        severity_counts = {s: 0 for s in Severity}
        for f in findings:
            severity_counts[f.severity] += 1

        lines.extend([
            "## Summary by Severity",
            "",
            "| Severity | Count |",
            "| :--- | :--- |",
            f"| CRITICAL | {severity_counts[Severity.CRITICAL]} |",
            f"| HIGH | {severity_counts[Severity.HIGH]} |",
            f"| MEDIUM | {severity_counts[Severity.MEDIUM]} |",
            f"| LOW | {severity_counts[Severity.LOW]} |",
            "",
            "## Detailed Findings",
            "",
        ])

        if not findings:
            lines.append("No security policy violations detected.")
            return "\n".join(lines)

        for idx, f in enumerate(findings, start=1):
            lines.extend([
                f"### {idx}. [{f.severity.value}] {f.title} ({f.rule_id})",
                "",
                f"- Line: {f.line_number if f.line_number else 'N/A'}",
                f"- Description: {f.description}",
                f"- Match Snippet: {_code_span(f.snippet)}",
                f"- Remediation: {f.recommendation}",
                "",
            ])

        return "\n".join(lines)
