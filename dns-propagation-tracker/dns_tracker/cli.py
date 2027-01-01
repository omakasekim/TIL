import argparse
import sys
from .tracker import DNSTracker

def main(argv=None):
    parser = argparse.ArgumentParser(prog="dns-track")
    parser.add_argument("domain")
    parser.add_argument("--timeout", type=float, default=2.0, help="seconds to wait per attempt (two attempts)")
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    tracker = DNSTracker(timeout=args.timeout)
    try:
        results = tracker.check_all(args.domain)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for r in results:
        print(f"{r.resolver:<12} ({r.address:<15}): {'OK' if r.ok else 'FAIL'} - {r.detail}")
    groups = tracker.group_by_answer(results)
    if len(groups) > 1:
        print("DISCREPANCY: resolvers returned different A records")
        for a_records, names in groups.items():
            print(f"  {', '.join(names)}: {', '.join(sorted(a_records))}")
    return 0 if len(groups) == 1 and all(r.ok for r in results) else 1

if __name__ == "__main__":
    sys.exit(main())
