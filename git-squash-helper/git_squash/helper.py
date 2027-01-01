import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import List, Optional

@dataclass
class CommitNode:
    commit_hash: str
    message: str
    files_changed: List[str]
    author: str = ""

@dataclass
class SquashedSummary:
    conventional_type: str
    scope: str
    description: str
    body_bullets: List[str]
    breaking_changes: List[str]

    def format_commit(self) -> str:
        scope_str = f"({self.scope})" if self.scope else ""
        header = f"{self.conventional_type}{scope_str}: {self.description}"
        lines = [header, ""]
        for b in self.body_bullets:
            lines.append(f"- {b}")
        if self.breaking_changes:
            lines.append("")
            for bc in self.breaking_changes:
                lines.append(f"BREAKING CHANGE: {bc}")
        return "\n".join(lines)

@dataclass
class CommitSummary:
    """A squash message written by hand or from the command line."""
    commit_type: str
    scope: str
    description: str
    bullet_points: List[str] = field(default_factory=list)
    breaking_changes: List[str] = field(default_factory=list)

    def format_conventional_commit(self) -> str:
        scope_str = f"({self.scope})" if self.scope else ""
        parts = [f"{self.commit_type}{scope_str}: {self.description}"]
        if self.bullet_points:
            parts.append("\n".join(f"- {b}" for b in self.bullet_points))
        if self.breaking_changes:
            parts.append("\n".join(f"BREAKING CHANGE: {bc}" for bc in self.breaking_changes))
        return "\n\n".join(parts)

@dataclass
class ParsedMessage:
    """The parts of one commit message, split as Conventional Commits v1.0.0 describes."""
    declared_type: str
    subject: str
    breaking: Optional[str]

    PREFIX_REGEX = re.compile(
        r"(feat|fix|docs|test|refactor|perf|build|chore|ci|style|revert)(?:\([^)]*\))?(!?):\s*", re.IGNORECASE)
    FOOTER_REGEX = re.compile(r"(?:^|\n)BREAKING(?:[ -]CHANGES?)?:\s*(\S[^\n]*)", re.IGNORECASE)

    @classmethod
    def parse(cls, message: str) -> "ParsedMessage":
        first_line = message.strip().split("\n")[0].strip()
        m = cls.PREFIX_REGEX.match(first_line)
        subject = first_line[m.end():] if m else first_line
        footer = cls.FOOTER_REGEX.search(message)
        breaking = footer.group(1).strip() if footer else subject if m and m.group(2) and subject else None
        if footer and footer.start() == 0:
            subject = breaking
        return cls(m.group(1).lower() if m else "", subject, breaking)

class CommitClusterer:
    """Tokenization and common-folder detection for a series of commits."""
    STOPWORDS = {"a", "an", "the", "in", "on", "at", "to", "for", "of", "and", "or", "is", "it"}

    @classmethod
    def tokenize(cls, text: str) -> List[str]:
        words = re.findall(r"[a-zA-Z0-9_-]+", text.lower())
        return [w for w in words if w not in cls.STOPWORDS and len(w) > 1]

    @classmethod
    def find_common_scope(cls, files: List[str]) -> str:
        if not files:
            return ""
        # Find directory common prefix
        dirs = [f.split("/")[0] for f in files if "/" in f]
        if dirs and len(set(dirs)) == 1:
            return dirs[0]
        return ""

class GitSquashHelper:
    """
    Infers the Conventional Commits type of a series of commits and combines
    their messages into one squash message without repeated lines.
    """
    TYPE_KEYWORDS = {
        "fix": ["fix", "bug", "patch", "repair", "resolve", "error", "crash"],
        "feat": ["add", "feature", "new", "addition", "implement", "support", "create"],
        "docs": ["doc", "document", "readme", "comment", "guide", "tutorial"],
        "test": ["test", "mock", "assert", "coverage", "fixture"],
        "refactor": ["refactor", "cleanup", "reorganize", "structure", "restructure", "simplify"],
        "perf": ["perf", "performance", "optimize", "speed", "speedup", "cache", "latency"],
    }

    # Endings a keyword may take, so that 'fix' matches 'fixes' but not 'prefix'.
    ENDING_REGEX = r"(?:e?s|e?d|ing|ation)?"

    @classmethod
    def _matches(cls, keyword: str, token: str) -> bool:
        stem = keyword
        if keyword.endswith("e"):
            stem = keyword[:-1] + "e?"
        elif keyword.endswith("ify"):
            stem = keyword[:-1] + "(?:y|i)"
        prefix = "(?:hot|bug)?" if keyword == "fix" else ""
        return re.fullmatch(prefix + stem + cls.ENDING_REGEX, token) is not None

    @classmethod
    def infer_type(cls, messages: List[str]) -> str:
        """
        The type whose keywords appear most often; on a tie, the type seen first.
        A message with a prefix such as 'docs:' counts for that type alone.
        """
        scores = defaultdict(int)
        for msg in messages:
            parsed = ParsedMessage.parse(msg)
            tokens = CommitClusterer.tokenize(parsed.subject)
            hits = [commit_type for t in tokens for commit_type, kw_list in cls.TYPE_KEYWORDS.items()
                    if any(cls._matches(kw, part) for kw in kw_list for part in re.split("[_-]", t))]
            if parsed.declared_type:
                scores[parsed.declared_type] += max(1, len(hits))
            else:
                for commit_type in hits:
                    scores[commit_type] += 1

        if not scores:
            return "feat"
        return max(scores.items(), key=lambda x: x[1])[0]

    infer_type_from_messages = infer_type

    @classmethod
    def summarize(cls, messages: List[str], scope: str = "") -> CommitSummary:
        """One message for all: the first subject as title, the others as bullets."""
        parsed = [ParsedMessage.parse(m) for m in messages]
        subjects = list(dict.fromkeys(p.subject for p in parsed if p.subject))
        if not subjects:
            raise ValueError("no commit message given")
        return CommitSummary(
            commit_type=cls.infer_type(messages),
            scope=scope,
            description=subjects[0],
            bullet_points=subjects[1:],
            breaking_changes=list(dict.fromkeys(p.breaking for p in parsed if p.breaking)),
        )

    @classmethod
    def synthesize_squash(cls, commits: List[CommitNode]) -> SquashedSummary:
        messages = [c.message for c in commits]
        all_files = [f for c in commits for f in c.files_changed]

        ctype = cls.infer_type(messages)
        scope = CommitClusterer.find_common_scope(all_files)

        parsed = [ParsedMessage.parse(msg) for msg in messages]
        breaking = list(dict.fromkeys(p.breaking for p in parsed if p.breaking))
        # Unique bullet points, with a capital first letter and the rest as written
        bullets = list(dict.fromkeys(p.subject[:1].upper() + p.subject[1:] for p in parsed if p.subject))

        primary_desc = bullets[0] if bullets else "Consolidated changes"

        return SquashedSummary(
            conventional_type=ctype,
            scope=scope,
            description=primary_desc,
            body_bullets=bullets,
            breaking_changes=breaking,
        )
