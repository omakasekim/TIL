import argparse
import csv
import sqlite3
import sys
from .executor import CSVSQLExecutor

def main(argv=None):
    parser = argparse.ArgumentParser(prog="csv-sql")
    parser.add_argument("--table", action="append", default=[], metavar="FILE=NAME",
                        help="load FILE as table NAME; .tsv and .tab files are split on tabs")
    parser.add_argument("--encoding", default="utf-8-sig", help="text encoding of the files (default: UTF-8)")
    parser.add_argument("query", help="SQL query to execute")
    args = parser.parse_args(argv)

    engine = CSVSQLExecutor()
    try:
        for t in args.table:
            path, _, name = t.rpartition("=")
            if not path or not name:
                raise ValueError(f"--table needs FILE=NAME, not {t!r}")
            engine.load_csv(path, name, encoding=args.encoding)
        headers, rows = engine.query(args.query)
    except (ValueError, LookupError, OSError, csv.Error, sqlite3.Error, sqlite3.Warning) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        engine.close()
    print(" | ".join(headers))
    print("-" * 50)
    for r in rows:
        print(" | ".join("" if x is None else str(x) for x in r))
    return 0

if __name__ == "__main__":
    sys.exit(main())
