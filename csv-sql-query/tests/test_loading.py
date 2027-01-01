import contextlib
import csv
import io
import os
import random
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from csv_sql.cli import main as cli_main
from csv_sql.executor import CSVSQLExecutor, SchemaInferrer

ROOT = Path(__file__).resolve().parent.parent


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.engine = CSVSQLExecutor()
        self.addCleanup(self.engine.conn.close)

    def write(self, data, name="t.csv"):
        path = os.path.join(self.dir, name)
        Path(path).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path

    def rows(self, data, sql, name="t.csv"):
        self.engine.load_csv(self.write(data, name), "t")
        return self.engine.query(sql)[1]


class TestValues(Base):
    def test_leading_zeros_are_kept(self):
        self.assertEqual(self.rows("zip\n02139\n90210\n", "SELECT zip FROM t"), [("02139",), ("90210",)])

    def test_leading_zero_after_many_plain_numbers(self):
        data = "zip\n" + "90210\n" * 150 + "02139\n"
        self.assertEqual(self.rows(data, "SELECT zip FROM t WHERE zip LIKE '0%'"), [("02139",)])

    def test_integers_beyond_64_bits_are_kept(self):
        self.assertEqual(self.rows("id\n12345678901234567890\n9223372036854775807\n", "SELECT id FROM t"),
                         [("12345678901234567890",), ("9223372036854775807",)])

    def test_blank_cells_do_not_count_as_numbers(self):
        data = "id,total\n1,10\n2,\n3, \n4,20\n"
        self.assertEqual(self.rows(data, "SELECT AVG(total), COUNT(total), COUNT(*) FROM t"), [(15.0, 2, 4)])
        self.assertEqual(self.engine.query("SELECT id FROM t WHERE total > 5 ORDER BY id")[1], [(1,), (4,)])

    def test_scientific_notation_compares_as_number(self):
        self.assertEqual(self.rows("v\n0.5\n1e-05\n.25\n", "SELECT v FROM t WHERE v > 0.1 ORDER BY v"),
                         [(0.25,), (0.5,)])
        self.assertEqual(SchemaInferrer.infer_type(["12E5", "7"]), "TEXT")

    def test_every_value_survives_loading(self):
        rng = random.Random(3)
        makers = [lambda: str(rng.randint(-10 ** 18, 10 ** 18)), lambda: f"{rng.uniform(-9, 9):.6f}",
                  lambda: f"{rng.randint(0, 999):05d}", lambda: str(rng.randint(10 ** 18, 10 ** 21)),
                  lambda: rng.choice(["a,b", 'q"q', "two\r\nlines", "é", " x "]), lambda: ""]
        for trial in range(60):
            kinds = [rng.sample(makers, rng.randint(1, 2)) for _ in range(4)]
            table = [[rng.choice(k)() for k in kinds] for _ in range(12)]
            buf = io.StringIO()
            csv.writer(buf).writerows([["a", "b", "c", "d"]] + table)
            name = f"t{trial}"
            self.engine.load_csv(self.write(buf.getvalue()), name)
            got = self.engine.query(f"SELECT * FROM {name}")[1]
            self.assertEqual(len(got), 12)
            for want_row, got_row in zip(table, got):
                for want, have in zip(want_row, got_row):
                    if have is None:
                        self.assertEqual(want, "")
                    elif isinstance(have, str):
                        self.assertEqual(have, want)
                    elif isinstance(have, int):
                        self.assertEqual(have, int(want))
                    else:
                        self.assertEqual(have, float(Decimal(want)))


class TestFiles(Base):
    def test_tsv(self):
        self.assertEqual(self.rows("id\tname\n1\tann, b\n", "SELECT name FROM t WHERE id = 1", "x.tsv"), [("ann, b",)])

    def test_byte_order_mark(self):
        self.assertEqual(self.rows(b"\xef\xbb\xbfid,n\n1,2\n", "SELECT n FROM t WHERE id = 1"), [(2,)])

    def test_headers_become_identifiers(self):
        self.engine.load_csv(self.write('Total ($),order date,2024,a,A,,user_id,"x""y"\n1,2,3,4,5,6,7,8\n'), "t")
        self.assertEqual(self.engine.query("SELECT * FROM t")[0],
                         ["Total", "order_date", "_2024", "a", "A_2", "column_6", "user_id", "x_y"])
        self.assertEqual(self.engine.query("SELECT Total, _2024, x_y FROM t")[1], [(1, 3, 8)])

    def test_short_rows_are_filled_at_any_depth(self):
        data = "a,b\n1\n" + "2,2\n" * 150 + "3\n\n"
        self.assertEqual(self.rows(data, "SELECT a, b FROM t WHERE b IS NULL"), [(1, None), (3, None)])

    def test_trailing_commas_are_accepted(self):
        self.assertEqual(self.rows("a,b\n1,2,,\n", "SELECT * FROM t"), [(1, 2)])

    def test_long_row_is_an_error_and_leaves_no_table(self):
        path = self.write("a,b\n" + "1,2\n" * 150 + "1,2,3\n")
        with self.assertRaisesRegex(ValueError, "line 152: 3 values for 2 columns"):
            self.engine.load_csv(path, "t")
        self.assertEqual(self.engine.query("SELECT name FROM sqlite_master")[1], [])
        self.assertEqual(self.rows("a\n1\n", "SELECT a FROM t"), [(1,)])

    def test_other_encodings_are_not_silently_damaged(self):
        path = self.write("name\ncafé\n".encode("cp1252"))
        with self.assertRaisesRegex(ValueError, "not valid utf-8 text"):
            self.engine.load_csv(path, "t")
        self.engine.load_csv(path, "t", encoding="cp1252")
        self.assertEqual(self.engine.query("SELECT name FROM t")[1], [("café",)])

    def test_table_may_be_called_staging(self):
        self.engine.load_csv(self.write("a\n1\n"), "staging")
        self.assertEqual(self.engine.query("SELECT a FROM staging")[1], [(1,)])


class TestCli(Base):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_join_from_readme(self):
        orders = self.write("user_id,total\n1,250\n2,99\n1,\n", "orders=2024.csv")
        users = self.write("id,name\n1,ann\n2,bob\n", "users.csv")
        code, out, _ = self.run_cli(
            "--table", orders + "=orders", "--table", users + "=users",
            "SELECT users.name, orders.total FROM orders JOIN users ON orders.user_id = users.id WHERE orders.total > 100")
        self.assertEqual((code, out.splitlines()[0], out.splitlines()[2:]), (0, "name | total", ["ann | 250"]))
        code, out, _ = self.run_cli("--table", orders + "=o", "SELECT total, user_id FROM o WHERE total IS NULL")
        self.assertEqual((code, out.splitlines()[2:]), (0, [" | 1"]))

    def test_errors_exit_two(self):
        good = self.write("a\n1\n")
        empty = self.write("", "empty.csv")
        for argv in (["--table", "missing.csv=t", "SELECT 1"], ["--table", good, "SELECT 1"],
                     ["--table", empty + "=t", "SELECT 1"], ["--table", good + "=t", "SELECT nope FROM t"],
                     ["--encoding", "no-such", "--table", good + "=t", "SELECT 1"]):
            with self.subTest(argv=argv):
                code, _, err = self.run_cli(*argv)
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith("error: "), err)

    def test_installed_command(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('[project.scripts]\ncsv-sql = "csv_sql.cli:main"\n', text)


if __name__ == "__main__":
    unittest.main()
