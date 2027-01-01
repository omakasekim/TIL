import contextlib
import io
import json
import random
import re
import tempfile
import unittest
from pathlib import Path

from json_schema_infer.cli import main as cli_main
from json_schema_infer.infer import infer_schema

ROOT = Path(__file__).resolve().parent.parent
FORMATS = {"uuid": r"[0-9a-f-]{36}", "uri": r"\w+://\S+", "email": r"\S+@\S+\.\S+"}


def accepts(schema, value):
    """Checks value against the keywords that the tool writes, as draft-07 defines them."""
    if "anyOf" in schema:
        return any(accepts(s, value) for s in schema["anyOf"])
    if not schema:
        return True
    kind = schema["type"]
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind in ("integer", "number"):
        return (number and (kind == "number" or value == int(value))
                and schema.get("minimum", value) <= value <= schema.get("maximum", value))
    if kind == "string":
        return isinstance(value, str) and ("format" not in schema or
                                           re.fullmatch(FORMATS[schema["format"]], value) is not None)
    if kind == "array":
        return isinstance(value, list) and all(accepts(schema["items"], x) for x in value)
    if kind == "object":
        return (isinstance(value, dict) and all(k in value for k in schema["required"])
                and all(accepts(s, value[k]) for k, s in schema["properties"].items() if k in value))
    return {"null": value is None, "boolean": isinstance(value, bool)}[kind]


def variant_lists(schema):
    if not schema:
        return
    if "anyOf" in schema:
        yield schema["anyOf"]
    for child in schema.get("anyOf", []) + [schema.get("items", {})] + list(schema.get("properties", {}).values()):
        yield from variant_lists(child)


class TestJoin(unittest.TestCase):
    def test_objects_in_an_array_keep_their_properties(self):
        self.assertEqual(
            infer_schema([{"id": 3, "tag": "x"}, {"id": 1, "ok": None}])["items"],
            {"type": "object", "properties": {"id": {"type": "integer", "minimum": 1, "maximum": 3},
                                              "tag": {"type": "string"}, "ok": {"type": "null"}},
             "required": ["id"]})

    def test_nested_arrays(self):
        self.assertEqual(infer_schema([[], [1], [7.5]])["items"],
                         {"type": "array", "items": {"type": "number", "minimum": 1, "maximum": 7.5}})
        self.assertEqual(infer_schema([]), {"type": "array", "items": {}})

    def test_integer_joins_number(self):
        self.assertEqual(infer_schema([1, 2.5])["items"], {"type": "number", "minimum": 1, "maximum": 2.5})
        self.assertEqual(infer_schema(["a", 1, None, 2.5])["items"],
                         {"anyOf": [{"type": "string"}, {"type": "number", "minimum": 1, "maximum": 2.5},
                                    {"type": "null"}]})

    def test_union_has_one_variant_for_each_type(self):
        self.assertEqual(infer_schema([1, "a", 9, "b"])["items"],
                         {"anyOf": [{"type": "integer", "minimum": 1, "maximum": 9}, {"type": "string"}]})

    def test_format_needs_every_string(self):
        self.assertEqual(infer_schema(["a@example.com", "hello"])["items"], {"type": "string"})
        self.assertEqual(infer_schema(["a@example.com", "b@example.org"])["items"],
                         {"type": "string", "format": "email"})

    def test_random_data_fits_its_own_schema(self):
        rng = random.Random(9)
        strings = ["", "x", "a@example.com", "https://example.com/?q=1", "123e4567-e89b-12d3-a456-426614174000"]

        def value(depth):
            pick = rng.randrange(5 if depth == 0 else 9)
            if pick < 5:
                return [None, rng.random() < 0.5, rng.randint(-9, 9), round(rng.uniform(-9, 9), 2),
                        rng.choice(strings)][pick]
            if pick < 7:
                return [value(depth - 1) for _ in range(rng.randint(0, 4))]
            return {k: value(depth - 1) for k in rng.sample("abcd", rng.randint(0, 3))}
        for _ in range(1500):
            data = value(4)
            for bounds in (True, False):
                schema = infer_schema(data, track_bounds=bounds)
                self.assertTrue(accepts(schema, data), (data, schema))
                for variants in variant_lists(schema):
                    kinds = [v["type"].replace("integer", "number") for v in variants]
                    self.assertEqual(len(kinds), len(set(kinds)), schema)


class TestFormats(unittest.TestCase):
    def test_formats(self):
        cases = {"see a.b@home": None, "@user.name": None, "a@b@c.de": None, "first.last+tag@mail.example.org": "email",
                 "https://": None, "http://exa mple.com": None, "ftp://example.org/x%20y": "uri",
                 "zzzzzzzz-zzzz-zzzz-zzzz-zzzzzzzzzzzz": None, "this-is-not-a-uuid-but-36-chars-long": None,
                 "123E4567-E89B-12D3-A456-426614174000": "uuid"}
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(infer_schema(text).get("format"), want)


class TestCli(unittest.TestCase):
    def run_cli(self, data, *options):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "in.json")
            path.write_bytes(data)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli_main([str(path), *options])
        return code, out.getvalue(), err.getvalue()

    def test_readme_example(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        sample = re.search(r"echo '(.*)' > users.json", text).group(1)
        code, out, _ = self.run_cli(sample.encode())
        self.assertEqual(code, 0)
        self.assertIn(f"```json\n{out}```", text)

    def test_byte_order_mark_and_no_bounds(self):
        code, out, _ = self.run_cli(b"\xef\xbb\xbf[1]", "--no-bounds")
        self.assertEqual((code, json.loads(out)["items"]), (0, {"type": "integer"}))

    def test_errors_exit_two(self):
        for data in (b"{", b"[NaN]", b"[1e999]", b"\xff"):
            code, out, err = self.run_cli(data)
            self.assertEqual((code, out), (2, ""))
            self.assertTrue(err.startswith("error: "))

    def test_deep_nesting_gives_a_schema_or_an_error(self):
        for depth in range(300, 1100, 50):
            with self.subTest(depth=depth):
                code, out, err = self.run_cli(b'{"a":' * depth + b"1" + b"}" * depth)
                self.assertEqual((code, bool(out), bool(err)), (0, True, False) if code == 0 else (2, False, True))

    def test_values_outside_json(self):
        with self.assertRaises(TypeError):
            infer_schema({"a": {1, 2}})

    def test_installed_command(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('[project.scripts]\njson-schema-infer = "json_schema_infer.cli:main"\n', text)


if __name__ == "__main__":
    unittest.main()
