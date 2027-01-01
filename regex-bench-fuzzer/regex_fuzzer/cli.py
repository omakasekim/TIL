import argparse
import re
import sys
from .fuzzer import ReDoSFuzzer

def main(argv=None):
    parser = argparse.ArgumentParser(prog="regex-fuzz")
    parser.add_argument("pattern")
    parser.add_argument("--timeout", type=float, default=0.5,
                        help="Seconds after which a search is stopped (default: 0.5)")
    args = parser.parse_args(argv)
    try:
        res = ReDoSFuzzer(timeout_threshold=args.timeout).test_pattern(args.pattern)
    except re.error as exc:
        print(f"error: invalid pattern: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        parser.error(str(exc))
    stopped = " (stopped at the time limit)" if res.timed_out else ""
    print(f"Pattern: {res.pattern}")
    print(f"Catastrophic Backtracking Detected: {res.is_vulnerable}")
    print(f"Growth: {res.complexity.value}")
    print(f"Max Search Duration: {res.max_duration_sec:.4f}s{stopped}")
    if res.is_vulnerable:
        prefix, pump, suffix = res.attack
        print(f"Attack String: {prefix!r} + {pump!r} * {res.timing_points[-1][0]} + {suffix!r}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
