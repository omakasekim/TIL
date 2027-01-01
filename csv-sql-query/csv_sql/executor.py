import csv
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

BLANKS = " \t\r\n"

@dataclass
class ColumnTypeSpec:
    name: str
    sqlite_type: str

class SchemaInferrer:
    """
    Chooses a column type that keeps every value intact. A column with an
    integer that has leading zeros (ZIP codes, account numbers) or does not fit
    in 64 bits stays TEXT, because a numeric column would change it.
    """
    INT_RE = re.compile(r"[+-]?(0|[1-9][0-9]*)")
    # An exponent needs a sign or a decimal point, so that codes like 12E5 stay text.
    REAL_RE = re.compile(
        r"[+-]?(?:(?:0|[1-9][0-9]*)?\.[0-9]+(?:[eE][+-]?[0-9]+)?|(?:0|[1-9][0-9]*)(?:\.(?:[eE][+-]?[0-9]+)?|[eE][+-][0-9]+))")
    ORDER = ("", "INTEGER", "REAL", "TEXT")

    @classmethod
    def value_type(cls, value: Optional[str]) -> str:
        """Type of one cell; '' for a blank cell, which fits any type."""
        v = value.strip(BLANKS) if value else ""
        if not v:
            return ""
        if cls.INT_RE.fullmatch(v):
            return "INTEGER" if len(v) < 21 and -2 ** 63 <= int(v) < 2 ** 63 else "TEXT"
        return "REAL" if cls.REAL_RE.fullmatch(v) else "TEXT"

    @classmethod
    def widest(cls, a: str, b: str) -> str:
        return max(a, b, key=cls.ORDER.index)

    @classmethod
    def infer_type(cls, samples: Iterable[Optional[str]]) -> str:
        found = ""
        for s in samples:
            found = cls.widest(found, cls.value_type(s))
        return found or "TEXT"

class QueryOptimizer:
    """
    Finds unqualified columns compared in WHERE, AND, OR and ON (...) clauses
    and suggests a single-column B-tree index for each, created before the query
    runs. For qualified names (t.col) SQLite's own planner decides.
    """
    WHERE_COL_RE = re.compile(r"(?:WHERE|AND|OR)\s+[\"'`]?([A-Za-z_][A-Za-z0-9_]*)[\"'`]?\s*(?:=|<|>|LIKE|IN)", re.IGNORECASE)
    JOIN_COL_RE = re.compile(r"(?:ON|USING)\s*\(\s*[\"'`]?([A-Za-z_][A-Za-z0-9_]*)[\"'`]?\s*=", re.IGNORECASE)

    @classmethod
    def suggest_indexes(cls, sql: str, table_name: str, valid_columns: List[str]) -> List[str]:
        cols = set(cls.WHERE_COL_RE.findall(sql) + cls.JOIN_COL_RE.findall(sql))
        cols = {c for c in cols if c in valid_columns}
        indexes = []
        for c in sorted(cols):
            indexes.append(f'CREATE INDEX IF NOT EXISTS "idx_{table_name}_{c}" ON "{table_name}" ("{c}")')
        return indexes

def clean_headers(headers: List[str]) -> List[str]:
    """Turns headers into unique identifiers that SQL accepts without quotes
    (unless they are SQL keywords): 'Total ($)' -> 'Total', '2024' -> '_2024'."""
    names: List[str] = []
    used = set()
    for i, header in enumerate(headers, start=1):
        base = re.sub(r"\W+", "_", re.sub(r"^\W+|\W+$", "", header)) or f"column_{i}"
        if base[0].isdigit():
            base = "_" + base
        name, n = base, 2
        while name.lower() in used:
            name, n = f"{base}_{n}", n + 1
        used.add(name.lower())
        names.append(name)
    return names

def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'

class CSVSQLExecutor:
    """
    CSV query engine over in-memory SQLite with schema inference,
    automatic B-tree indexes, and EXPLAIN QUERY PLAN inspection.
    """
    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        self.table_columns: Dict[str, List[str]] = {}

    def close(self):
        self.conn.close()

    def load_csv(
        self,
        file_path: str,
        table_name: str,
        sample_rows: Optional[int] = None,
        delimiter: Optional[str] = None,
        encoding: str = "utf-8-sig",
    ):
        """
        Loads a file into a new table. Files ending in .tsv or .tab are split on
        tabs and all others on commas, unless delimiter is given. Column types
        come from every row, or from the first sample_rows rows if that is set.

        Blank cells in numeric columns become NULL, so that SUM, AVG and
        comparisons leave them out. Short rows are filled with NULL and empty
        lines are skipped; a row with more values than the header is an error.
        """
        path = Path(file_path)
        if delimiter is None:
            delimiter = "\t" if path.suffix.lower() in (".tsv", ".tab") else ","
        csv.field_size_limit(2 ** 31 - 1)
        try:
            with open(path, "r", encoding=encoding, newline="") as f:
                self._load(csv.reader(f, delimiter=delimiter), file_path, table_name, sample_rows)
        except UnicodeDecodeError as exc:
            raise ValueError(f"{file_path}: not valid {exc.encoding} text; give the file's encoding") from exc

    def _load(self, reader, file_path: str, table_name: str, sample_rows: Optional[int]):
        header = next((row for row in reader if row), None)
        if header is None:
            raise ValueError(f"{file_path}: no header line")
        columns = clean_headers(header)
        width = len(columns)
        types = [""] * width

        def rows():
            count = 0
            for row in reader:
                if not row:
                    continue
                if len(row) > width:
                    if any(cell.strip(BLANKS) for cell in row[width:]):
                        raise ValueError(
                            f"{file_path}, line {reader.line_num}: {len(row)} values for {width} columns")
                    row = row[:width]
                if sample_rows is None or count < sample_rows:
                    for i, cell in enumerate(row):
                        types[i] = SchemaInferrer.widest(types[i], SchemaInferrer.value_type(cell))
                count += 1
                yield row + [None] * (width - len(row))

        # The types are known only after the last row, so the rows go through an
        # untyped staging table, which is dropped even if the file is bad.
        try:
            with self.conn:
                self.conn.execute(f"CREATE TEMP TABLE staging ({', '.join(map(_quote, columns))})")
                self.conn.executemany(f"INSERT INTO temp.staging VALUES ({', '.join('?' * width)})", rows())
                types = [t or "TEXT" for t in types]
                table = "main." + _quote(table_name)
                self.conn.execute(
                    f"CREATE TABLE {table} ({', '.join(f'{_quote(c)} {t}' for c, t in zip(columns, types))})")
                trimmed = "NULLIF(TRIM({0}, char(32, 9, 13, 10)), '')"
                cells = [_quote(c) if t == "TEXT" else trimmed.format(_quote(c)) for c, t in zip(columns, types)]
                self.conn.execute(f"INSERT INTO {table} SELECT {', '.join(cells)} FROM temp.staging ORDER BY rowid")
        finally:
            self.conn.execute("DROP TABLE IF EXISTS temp.staging")
            self.conn.commit()
        self.table_columns[table_name] = columns

    def query(self, sql: str, auto_index: bool = True) -> Tuple[List[str], List[Tuple[Any, ...]]]:
        if auto_index:
            for tbl, cols in self.table_columns.items():
                if tbl.lower() in sql.lower():
                    for idx_stmt in QueryOptimizer.suggest_indexes(sql, tbl, cols):
                        self.conn.execute(idx_stmt)
            self.conn.commit()

        cur = self.conn.cursor()
        cur.execute(sql)
        headers = [desc[0] for desc in cur.description] if cur.description else []
        rows = cur.fetchall()
        return headers, rows

    def explain(self, sql: str) -> List[Tuple[int, int, int, str]]:
        cur = self.conn.cursor()
        cur.execute(f"EXPLAIN QUERY PLAN {sql}")
        return cur.fetchall()
