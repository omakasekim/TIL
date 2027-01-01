import contextlib
import io
import random
import tempfile
import unittest
from pathlib import Path

from md_auditor.auditor import MarkdownLinkAuditor
from md_auditor.cli import main as cli_main
from md_auditor.graph import TarjanSCC


class TreeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.auditor = MarkdownLinkAuditor()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def broken(self, text, name="doc.md"):
        """Targets reported as broken in a file with this text, by both entry points."""
        path = self.write(name, text)
        single = [(f.line_number, f.target_link) for f in self.auditor.audit_file(path, self.root)]
        report = self.auditor.audit_directory(self.root)
        self.assertEqual([(f.line_number, f.target_link) for f in report.broken_links
                          if f.source_file == name], single)
        return [target for _, target in single]

    def run_cli(self, path):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main([str(path)])
        return code, out.getvalue(), err.getvalue()


class TestTargets(TreeTest):
    def test_valid_link_forms(self):
        self.write("my file.md", "# Hello World\n")
        self.write("a_(b).md", "x")
        self.write("img.png", "")
        self.write("src/tool.py", "pass\n")
        self.assertEqual(self.broken(
            "# Top\n"
            "[a](<my file.md>) [b](my%20file.md#hello-world) [c](a_(b).md) [d](img.png \"Title\")\n"
            "![](img.png) [e](img.png?raw=true) [f](src/tool.py#L1) [g](/src/tool.py) [h](#) [i](#top)\n"
            "[j](tel:+123) [k](//example.com/x) [l](HTTPS://example.com) [m]\n\n[m]: src/tool.py\n"), [])

    def test_missing_targets_are_found(self):
        self.write("img.png", "")
        self.assertEqual(self.broken(
            "[![badge](img.png)](gone.md)\n"
            "![](none.png)\n"
            "[long\ntext](lost.md)\n\n"
            "[ref]\n\n[ref]: missing.md 'Title'\n"
            "[t](away.md \"Title\") [s](no such file.md)\n"),
            ["gone.md", "none.png", "lost.md", "missing.md", "away.md", "no such file.md"])

    def test_anchor_in_a_file_outside_the_audited_folder(self):
        self.write("guide.md", "# Setup\n")
        path = self.write("docs/a.md", "[x](../guide.md#setup)\n[y](../guide.md#nope)\n")
        report = self.auditor.audit_directory(path.parent)
        self.assertEqual([(f.line_number, f.target_link) for f in report.broken_links],
                         [(2, "../guide.md#nope")])

    def test_code_and_comments_are_not_links(self):
        self.assertEqual(self.broken(
            "---\ntitle: x\n---\n```md\n[a](gone.md)\n# Fake\n```\n~~~~\n~~~\n[b](gone.md)\n~~~~\n"
            "`[c](gone.md)` <!-- [d](gone.md)\n-->\n[e](#fake)\n"), ["#fake"])


class TestAnchors(TreeTest):
    def test_header_forms(self):
        text = (
            "# 프로젝트 소개\n## snake_case `List<T>`\n## Q & A\n## Same\n## Same\n"
            "## A [link](x.md) here ##\nSetext Title\n===\n"
            "## Écran _bold_\n## <a name=\"Custom\"></a>Named\n")
        anchors = MarkdownLinkAuditor._anchors(text)
        for anchor in ("프로젝트-소개", "snake_case-listt", "q--a", "q-a", "same", "same-1",
                       "a-link-here", "setext-title", "écran-bold", "custom", "named"):
            with self.subTest(anchor=anchor):
                self.assertIn(anchor, anchors)
        self.assertNotIn("same-2", anchors)

    def test_korean_anchor_links(self):
        self.assertEqual(self.broken(
            "[a](#설치-방법) [b](#%EC%84%A4%EC%B9%98-%EB%B0%A9%EB%B2%95) [c](#없음)\n\n## 설치 방법\n"), ["#없음"])


class TestGraph(unittest.TestCase):
    def test_long_chain_does_not_exceed_recursion_limit(self):
        adj = {str(i): {str(i + 1)} for i in range(5000)}
        self.assertEqual(TarjanSCC(adj).compute_scc(), [])
        adj["5000"] = {"0"}
        self.assertEqual([len(c) for c in TarjanSCC(adj).compute_scc()], [5001])

    def test_components_against_reachability(self):
        rng = random.Random(7)
        for _ in range(200):
            n = rng.randint(1, 8)
            adj = {i: {rng.randrange(n) for _ in range(rng.randint(0, 3))} for i in range(n)}
            reach = {i: {i} | adj[i] for i in range(n)}
            for k in range(n):
                for i in range(n):
                    if k in reach[i]:
                        reach[i] |= reach[k]
            expected = {frozenset(j for j in reach[i] if i in reach[j]) for i in range(n)}
            got = {frozenset(c) for c in TarjanSCC(adj).compute_scc()}
            self.assertEqual(got, {c for c in expected if len(c) > 1})


class TestCli(TreeTest):
    def test_exit_codes(self):
        self.write("ok.md", "# A\n[a](#a)\n")
        self.assertEqual(self.run_cli(self.root)[:2], (0, "All internal links and anchors valid.\n"))
        bad = self.write("bad.md", "\n[a](gone.md)\n")
        code, out, _ = self.run_cli(self.root)
        self.assertEqual(code, 1)
        self.assertIn(f"{bad}:2 -> gone.md (File gone.md does not exist)", out)
        self.assertIn("Total broken links: 1", out)
        self.assertEqual(self.run_cli(bad)[0], 1)

    def test_nothing_to_audit_is_an_error(self):
        for path in (self.root / "typo", self.root):
            code, out, err = self.run_cli(path)
            self.assertEqual((code, out), (2, ""))
            self.assertTrue(err.startswith("error: "))


if __name__ == "__main__":
    unittest.main()
