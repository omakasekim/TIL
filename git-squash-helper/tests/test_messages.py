import contextlib
import io
import re
import unittest
from pathlib import Path

from git_squash.helper import CommitNode, GitSquashHelper

ROOT = Path(__file__).resolve().parent.parent


def squash(*messages):
    return GitSquashHelper.synthesize_squash([CommitNode("h", m, []) for m in messages]).format_commit()


class TestTypeInference(unittest.TestCase):
    def test_keywords_match_whole_words(self):
        cases = {"Rewrite address lookup, fix": "fix", "Debug page tutorial": "docs", "Latest prefix, optimized": "perf",
                 "Simplified renewal": "refactor", "Improve documentation of tested code path guide": "docs",
                 "Hotfix for login": "fix", "Restructured modules": "refactor", "Implements caching": "feat"}
        for message, want in cases.items():
            with self.subTest(message=message):
                self.assertEqual(GitSquashHelper.infer_type([message]), want)

    def test_declared_type_wins_over_keywords(self):
        self.assertEqual(GitSquashHelper.infer_type(["docs: add new feature guide and support page"]), "docs")
        self.assertEqual(GitSquashHelper.infer_type(["chore(deps): bump"]), "chore")


class TestSynthesis(unittest.TestCase):
    def test_case_is_kept(self):
        self.assertIn("- Add OAuth support for AWS", squash("add OAuth support for AWS"))

    def test_every_prefix_is_removed_once(self):
        for prefix in ("feat", "fix(api)", "docs", "perf", "chore", "ci", "build", "style", "feat!", "fix(db)!"):
            with self.subTest(prefix=prefix):
                kind = re.match("[a-z]+", prefix).group()
                self.assertTrue(squash(f"{prefix}: tune X").startswith(f"{kind}: Tune X\n"))

    def test_breaking_changes(self):
        self.assertNotIn("BREAKING", squash("fix line break rendering", "stop breaking long lines"))
        self.assertTrue(squash("feat!: drop the v1 API").endswith("\n\nBREAKING CHANGE: drop the v1 API"))
        text = squash("feat: new tokens\n\nLong text.\n\nBREAKING CHANGE: old tokens stop working")
        self.assertEqual(text, "feat: New tokens\n\n- New tokens\n\nBREAKING CHANGE: old tokens stop working")


class TestCli(unittest.TestCase):
    def run_cli(self, *messages):
        from git_squash.cli import main as cli_main
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(list(messages))
        return code, out.getvalue(), err.getvalue()

    def test_readme_example(self):
        code, out, _ = self.run_cli("add user authentication", "fix token expiry bug", "add unit tests for login")
        self.assertEqual(code, 0)
        self.assertIn(f"```\n{out}```", (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_prefixes_repeats_and_single_message(self):
        _, out, _ = self.run_cli("feat(auth): add login", "fix: typo", "fix: typo", "add login")
        self.assertEqual(out.splitlines()[1:], ["feat: add login", "", "- typo"])
        _, out, _ = self.run_cli("fix: typo")
        self.assertEqual(out.splitlines()[1:], ["fix: typo"])

    def test_blank_message(self):
        for message in (" ", "feat:"):
            code, _, err = self.run_cli(message)
            self.assertEqual(code, 2)
            self.assertTrue(err.startswith("error: "))
        self.assertEqual(self.run_cli("feat:", "fix: typo", "")[1].splitlines()[1:], ["feat: typo"])

    def test_readme_python_example(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        code = re.search(r"```python\n(.*?)```", text, re.DOTALL).group(1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            exec(compile(code, "README.md", "exec"), {})
        self.assertEqual(out.getvalue(), "fix(db): fix database connection pool leak\n\n- update timeout settings\n"
                                         "feat(auth): Add login\n\n- Add login\n")

    def test_installed_command(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('[project.scripts]\ngit-squash = "git_squash.cli:main"\n', text)


if __name__ == "__main__":
    unittest.main()
