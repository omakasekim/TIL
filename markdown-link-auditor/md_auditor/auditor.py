import html
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Set, Tuple
from urllib.parse import unquote
from .graph import DocumentationGraph

@dataclass
class LinkFinding:
    source_file: str
    target_link: str
    line_number: int
    is_broken: bool
    reason: str

@dataclass
class CorpusAuditReport:
    broken_links: List[LinkFinding]
    cycles: List[List[str]]
    orphaned_files: List[str]
    total_files: int
    total_links: int

MARKDOWN_SUFFIXES = (".md", ".markdown")

def _blank(match: "re.Match[str]") -> str:
    """Replaces everything but line breaks by spaces, so offsets and line numbers stay."""
    return re.sub(r"[^\n]", " ", match.group(0))

class MarkdownLinkAuditor:
    """
    Analyzes markdown documents for dead links, missing header anchors,
    cyclic reference clusters, and unreachable documentation islands.
    Text in fenced code blocks, code spans and HTML comments is not treated as links
    or headers.
    """
    HEADER_REGEX = re.compile(r"^ {0,3}#{1,6}[ \t]+(.+?)[ \t]*$")
    SETEXT_REGEX = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
    FENCE_REGEX = re.compile(r"^[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t]+)*(`{3,}|~{3,})([^\n]*)$")
    CODE_SPAN_REGEX = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
    COMMENT_REGEX = re.compile(r"<!--.*?-->", re.DOTALL)
    FRONT_MATTER_REGEX = re.compile(r"\A---[ \t]*\n.*?^---[ \t]*$", re.DOTALL | re.MULTILINE)
    DEFINITION_REGEX = re.compile(r"^ {0,3}\[(?!\^)[^\]\n]+\]:[ \t]*(<[^>\n]*>|\S+)", re.MULTILINE)
    HTML_ANCHOR_REGEX = re.compile(r"<[A-Za-z][^<>]*?\s(?:id|name)\s*=\s*[\"']?([^\"'\s>]+)")
    TITLE_REGEX = re.compile(r"\s+(?:\"[^\"]*\"|'[^']*'|\([^()]*\))\s*\)|\s*\)")
    SCHEME_REGEX = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+:|//")

    # ------------------------------------------------------------------- slugs

    @staticmethod
    def _plain_header_text(header: str) -> str:
        """Header text as rendered: markup, link targets and HTML tags removed."""
        pieces = []
        # Odd pieces are the contents of code spans, which are kept as they are.
        for i, piece in enumerate(re.split(r"(?<!`)`+(?!`)", header)):
            if i % 2 == 0:
                piece = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", piece)
                piece = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", piece)
                piece = re.sub(r"</?[A-Za-z][^>]*>", "", piece)
                piece = re.sub(r"(?<!\w)(_{1,3})(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", piece)
                piece = html.unescape(piece)
            pieces.append(piece)
        return "".join(pieces).strip()

    @staticmethod
    def _keep_word_characters(text: str) -> str:
        return "".join(
            ch for ch in text
            if ch in " -" or unicodedata.category(ch)[0] in "LM" or unicodedata.category(ch) in ("Nd", "Nl", "Pc"))

    @classmethod
    def github_slug(cls, header: str) -> str:
        """Anchor as GitHub builds it: every space becomes a hyphen, runs are kept."""
        text = re.sub(r"\s", " ", cls._plain_header_text(header)).lower()
        return cls._keep_word_characters(text).replace(" ", "-")

    @classmethod
    def slugify_header(cls, header: str) -> str:
        """Anchor as GitLab builds it: runs of spaces and hyphens become one hyphen."""
        text = re.sub(r"^#+\s*", "", header.strip())
        slug = cls.github_slug(text).replace("\ufe0f", "")
        return re.sub(r"-+", "-", slug).strip("-")

    # ----------------------------------------------------------------- parsing

    @classmethod
    def _without_blocks(cls, content: str) -> str:
        """Blanks front matter, fenced code blocks and HTML comments."""
        content = content.replace("\r\n", "\n")
        content = cls.FRONT_MATTER_REGEX.sub(_blank, content)
        lines = content.split("\n")
        fence = ""
        for i, line in enumerate(lines):
            m = cls.FENCE_REGEX.match(line)
            if fence:
                if m and m.group(1).startswith(fence) and not m.group(2).strip():
                    fence = ""
                lines[i] = " " * len(line)
            elif m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
                fence = m.group(1)
                lines[i] = " " * len(line)
        return cls.COMMENT_REGEX.sub(_blank, "\n".join(lines))

    @classmethod
    def _headers(cls, text: str) -> Iterator[str]:
        previous = ""
        for line in text.split("\n"):
            m = cls.HEADER_REGEX.match(line)
            if m:
                yield re.sub(r"(?:^|[ \t]+)#+$", "", m.group(1))
                previous = ""
                continue
            if previous and cls.SETEXT_REGEX.match(line):
                yield previous
                previous = ""
                continue
            is_paragraph = line.strip() and not re.match(r"\s*(?:[-*+>|]|\d+[.)])\s|\s{4}", line)
            previous = line.strip() if is_paragraph else ""

    @classmethod
    def _anchors(cls, content: str) -> Set[str]:
        text = cls._without_blocks(content)
        anchors = {"", "top"}
        headers = list(cls._headers(text))
        for slugger in (cls.github_slug, cls.slugify_header):
            seen: Counter = Counter()
            for header in headers:
                slug = slugger(header)
                # Repeated headers get -1, -2, ...
                anchors.add(f"{slug}-{seen[slug]}" if seen[slug] else slug)
                seen[slug] += 1
        prose = cls.CODE_SPAN_REGEX.sub(_blank, text)
        anchors.update(name.lower() for name in cls.HTML_ANCHOR_REGEX.findall(prose))
        return anchors

    def extract_file_headers(self, path: Path) -> Set[str]:
        """Lower-case anchors a link may point to in this file."""
        return self._anchors(path.read_text(encoding="utf-8", errors="ignore"))

    @classmethod
    def _destination(cls, text: str, pos: int) -> Optional[str]:
        """Reads the link destination that starts right after '](' at pos."""
        while pos < len(text) and text[pos] in " \t\n":
            pos += 1
        if text.startswith("<", pos):
            end = text.find(">", pos)
            if end != -1 and "\n" not in text[pos:end] and cls.TITLE_REGEX.match(text, end + 1):
                return text[pos + 1:end]
        depth = 0
        end = pos
        while end < len(text) and not text[end].isspace():
            if text[end] == "\\" and end + 1 < len(text):
                end += 1
            elif text[end] == "(":
                depth += 1
            elif text[end] == ")":
                if depth == 0:
                    break
                depth -= 1
            end += 1
        if cls.TITLE_REGEX.match(text, end):
            return re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", text[pos:end])
        # Not valid Markdown, for example a file name with a bare space: still
        # check what was meant, up to the closing parenthesis on this line.
        m = re.compile(r"([^)\n]+)\)").match(text, pos)
        return m.group(1).strip() if m else None

    @classmethod
    def _links(cls, content: str) -> Iterator[Tuple[int, str]]:
        """Yields (line number, destination) for inline links, images and reference definitions."""
        text = cls.CODE_SPAN_REGEX.sub(_blank, cls._without_blocks(content))
        found: List[Tuple[int, str]] = []
        for m in re.finditer(r"(?<!\\)\]\(", text):
            paragraph = text.rfind("\n\n", 0, m.start()) + 1
            if text.rfind("[", paragraph, m.start()) == -1:
                continue
            url = cls._destination(text, m.end())
            if url is not None:
                found.append((m.start(), url))
        for m in cls.DEFINITION_REGEX.finditer(text):
            found.append((m.start(1), m.group(1).strip("<>")))
        line, last = 1, 0
        for offset, url in sorted(found):
            line += text.count("\n", last, offset)
            last = offset
            yield line, url

    # ---------------------------------------------------------------- checking

    def _check(self, url: str, md_path: Path, root: Path,
               cache: Dict[Path, Set[str]]) -> Tuple[Optional[str], Optional[Path]]:
        """Returns (reason if broken, local target file or None)."""
        if self.SCHEME_REGEX.match(url):
            return None, None
        file_part, _, fragment = url.partition("#")
        anchor = unquote(fragment)
        if file_part:
            name = unquote(file_part)
            base = root if name.startswith("/") else md_path.parent
            try:
                target = (base / name.lstrip("/")).resolve()
                if not target.exists() and "?" in name:
                    target = (base / name.partition("?")[0].lstrip("/")).resolve()
                if not target.exists():
                    return f"File {name} does not exist", None
            except (OSError, ValueError):
                return f"File {name} does not exist", None
        else:
            target = md_path.resolve()
        if anchor and target.suffix.lower() in MARKDOWN_SUFFIXES and target.is_file():
            if target not in cache:
                cache[target] = self.extract_file_headers(target)
            if anchor.lower() not in cache[target]:
                where = file_part and unquote(file_part) or "current file"
                return f"Anchor #{anchor} not found in {where}", target
        return None, target if file_part else None

    def audit_file(self, path: Path, root_dir: Optional[Path] = None) -> List[LinkFinding]:
        """
        Broken links of one file. Links that start with "/" are looked up in
        root_dir (default: the folder of the file).
        """
        path = Path(path)
        root = Path(root_dir) if root_dir is not None else path.parent
        cache: Dict[Path, Set[str]] = {}
        findings = []
        for line, url in self._links(path.read_text(encoding="utf-8", errors="ignore")):
            reason, _ = self._check(url, path, root, cache)
            if reason:
                findings.append(LinkFinding(str(path), url, line, True, reason))
        return findings

    @staticmethod
    def markdown_files(root_dir: Path) -> List[Path]:
        return sorted(p for p in Path(root_dir).rglob("*.md") if p.is_file())

    def audit_directory(self, root_dir: Path, entrypoints: Sequence[str] = ("README.md",)) -> CorpusAuditReport:
        root_dir = Path(root_dir)
        doc_graph = DocumentationGraph()
        broken: List[LinkFinding] = []
        md_files = self.markdown_files(root_dir)
        total_links = 0
        cache: Dict[Path, Set[str]] = {}

        for md_path in md_files:
            doc_graph.all_nodes.add(str(md_path.relative_to(root_dir)))

        for md_path in md_files:
            rel_src = str(md_path.relative_to(root_dir))
            for line, url in self._links(md_path.read_text(encoding="utf-8", errors="ignore")):
                total_links += 1
                reason, target = self._check(url, md_path, root_dir, cache)
                if reason:
                    broken.append(LinkFinding(rel_src, url, line, True, reason))
                if target is not None:
                    try:
                        doc_graph.add_edge(rel_src, str(target.relative_to(root_dir.resolve())))
                    except ValueError:
                        pass  # outside the audited folder

        return CorpusAuditReport(
            broken_links=broken,
            cycles=doc_graph.find_cycles(),
            orphaned_files=doc_graph.find_orphans(list(entrypoints)),
            total_files=len(md_files),
            total_links=total_links,
        )
