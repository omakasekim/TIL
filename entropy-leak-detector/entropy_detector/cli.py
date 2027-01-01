import argparse
import os
import sys
from pathlib import Path
from .detector import EntropyScanner

SKIPPED_DIRS = {".git", ".hg", ".svn"}

def decode(data):
    """UTF-8 text, or UTF-16 where a byte order mark says so."""
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    return data.decode(encoding, errors="replace")

def is_binary(data):
    return b"\x00" in data[:8192] and data[:2] not in (b"\xff\xfe", b"\xfe\xff")

def walk(folder, on_error):
    for root, dirs, files in os.walk(folder, onerror=on_error):
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRS)
        for name in sorted(files):
            path = Path(root, name)
            if path.is_file():  # not a socket, a pipe or a dangling link
                yield path

def main(argv=None):
    parser = argparse.ArgumentParser(prog="entropy-detect")
    parser.add_argument("paths", nargs="+", help="files, or folders to search for text files")
    parser.add_argument("--threshold", type=float, default=3.8,
                        help="bits per character for mixed tokens; scaled down for hex and single-case tokens")
    parser.add_argument("--word-perplexity", type=float, default=18.0,
                        help="tokens below this read like words and are left out; 0 reports them too")
    args = parser.parse_args(argv)
    scanner = EntropyScanner(threshold=args.threshold, word_perplexity=args.word_perplexity)
    found = failed = False

    def fail(exc):
        nonlocal failed
        failed = True
        print(f"error: {exc}", file=sys.stderr)

    def scan(path, skip_binary):
        nonlocal found
        try:
            data = path.read_bytes()
        except OSError as exc:
            fail(exc)
            return
        if skip_binary and is_binary(data):
            return
        for r in scanner.scan_text(decode(data)):
            found = True
            print(f"{path}:{r.line_number}: entropy {r.shannon_entropy:.2f}, "
                  f"perplexity {r.markov_perplexity:.0f}: {r.token}")

    for p in map(Path, args.paths):
        if p.is_dir():
            for path in walk(p, fail):
                scan(path, True)
        else:
            scan(p, False)
    return 2 if failed else 1 if found else 0

if __name__ == "__main__":
    sys.exit(main())
