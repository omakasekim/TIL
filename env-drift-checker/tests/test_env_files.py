import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from env_drift.checker import EnvDriftChecker
from env_drift.cli import main as cli_main
from env_drift.types import SemanticType, TypeLattice

ROOT = Path(__file__).resolve().parent.parent


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name, text):
        path = self.dir / name
        path.write_bytes(text.encode("utf-8"))
        return path


class TestParsing(Base):
    def parse(self, text):
        return EnvDriftChecker.parse_env_file(self.write("f", text))

    def test_comments(self):
        self.assertEqual(
            self.parse('A=1 # one\nB= # fill me in\nC=#fff\nD=x#y\nE="a # b" # c\nF=\'q\'\t# r\n  # G=1\nH=\n'),
            {"A": "1", "B": "", "C": "#fff", "D": "x#y", "E": "a # b", "F": "q", "H": ""})

    def test_export_bom_spaces_and_line_ends(self):
        self.assertEqual(self.parse("\ufeffA=1\r\nexport B = two words \r\n\texport\tC='3'\r\nexported=4"),
                         {"A": "1", "B": "two words", "C": "3", "exported": "4"})

    def test_multi_line_value_is_one_variable(self):
        key = "-----BEGIN KEY-----\nMIIEabcdEF==\nx = y\n-----END KEY-----"
        self.assertEqual(self.parse(f'A=1\nKEY="{key}"\nB=2\nK2=\'{key}\' # old\nC=3\n'),
                         {"A": "1", "KEY": key, "B": "2", "K2": key, "C": "3"})

    def test_names_with_dots_and_dashes(self):
        self.assertEqual(self.parse("spring.port=80\nx-key=1\n"), {"spring.port": "80", "x-key": "1"})

    def test_utf_16(self):
        path = self.dir / "wide"
        for encoding in ("utf-16-le", "utf-16-be"):
            path.write_bytes("\ufeffA=1\r\nB=\uac00\r\n".encode(encoding))
            self.assertEqual(EnvDriftChecker.parse_env_file(path), {"A": "1", "B": "\uac00"})

    def test_odd_quotes_do_not_swallow_lines(self):
        self.assertEqual(self.parse('A="open\nB=2\nC="x" y\nD=it\'s\nE="say \\"hi\\""\n'),
                         {"A": '"open', "B": "2", "C": '"x" y', "D": "it's", "E": 'say \\"hi\\"'})


class TestTypes(Base):
    def test_inference(self):
        cases = {"999.1.1.1": "STRING", "10.0.0.0/33": "STRING", "255.255.255.255/32": "IPV4",
                 '{"host": "db", "port": 5432}': "JSON", "[x]": "STRING", "[1, 2]": "JSON",
                 "the quick brown fox jumps": "STRING", "sqlite:///data/app.db": "URL"}
        for value, want in cases.items():
            with self.subTest(value=value):
                self.assertEqual(TypeLattice.infer(value), SemanticType(want))

    def mismatches(self, template, target):
        report = EnvDriftChecker.compare(self.write("a", f"K={template}\n"), self.write("b", f"K={target}\n"))
        return [m.variable for m in report.type_mismatches]

    def test_type_differences(self):
        fits = [("1", "4"), ("0", "0.5"), ("0.5", "1"), ("0.5", "3"), ("100000", "500"), ("8080", "70000"),
                ("true", "1"), ("localhost", "10.0.0.1"), ("changeme", "xK9_mQp01-aZ98Ywe1924Lksd_")]
        differs = [("8080", "http"), ("8080", "0.5"), ("true", "4"), ("10.0.0.1", "db"), ("https://a.b", "a.b")]
        for template, target in fits:
            with self.subTest(template=template, target=target):
                self.assertEqual(self.mismatches(template, target), [])
        for template, target in differs:
            with self.subTest(template=template, target=target):
                self.assertEqual(self.mismatches(template, target), ["K"])


class TestCli(Base):
    def run_cli(self, example, target):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(["--example", str(example), "--target", str(target)])
        return code, out.getvalue(), err.getvalue()

    def test_readme_output(self):
        example = self.write("ex", "DATABASE_URL=postgres://h/db\nREDIS_PORT=6379\nSTRIPE_PUBLIC_KEY=pk\nSMTP_PORT=25\n")
        target = self.write("t", "STRIPE_PUBLIC_KEY= # ask ops\nDEBUG_VERBOSE_LOGS=1\nSMTP_PORT=s3cret-word\n")
        code, out, _ = self.run_cli(example, target)
        self.assertEqual(code, 1)
        self.assertIn(f"```\n{out}```", (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_in_sync_only_when_nothing_differs(self):
        example = self.write("ex", "A=1\n")
        self.assertEqual(self.run_cli(example, self.write("t", "A=2\n"))[:2], (0, "Environment variables in sync.\n"))
        self.assertEqual(self.run_cli(example, self.write("t", "A=2\nB=\n"))[:2],
                         (0, "Undocumented in template (1): B\n"))

    def test_missing_files_exit_two(self):
        path = self.write("a", "A=1\n")
        for example, target in ((path, self.dir / "nope"), (self.dir / "nope", path)):
            code, out, err = self.run_cli(example, target)
            self.assertEqual((code, out), (2, ""))
            self.assertIn("nope", err)

    def test_installed_command(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('[project.scripts]\nenv-drift = "env_drift.cli:main"\n', text)


if __name__ == "__main__":
    unittest.main()
