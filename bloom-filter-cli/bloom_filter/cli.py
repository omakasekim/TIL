import argparse
import json
import os
import sys

from .filter import BloomFilter, BloomFormatError


def _items(args):
    items = list(args.items)
    if args.stdin:
        for line in sys.stdin:
            line = line.rstrip("\r\n")
            if line:
                items.append(line)
    if not items:
        raise ValueError("no items given (pass them as arguments or use --stdin)")
    return items


def _emit(args, payload, text_lines):
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2))
    else:
        for line in text_lines:
            print(line)


def cmd_demo(args):
    bf = BloomFilter(capacity=1000, false_positive_rate=0.01)
    bf.add("test-item")
    print("Contains 'test-item':", bf.contains("test-item"))
    print("Contains 'unknown':", bf.contains("unknown"))
    return 0


def cmd_create(args):
    if os.path.exists(args.file) and not args.force:
        print(f"error: {args.file} already exists (use --force to overwrite)", file=sys.stderr)
        return 2
    bf = BloomFilter(capacity=args.capacity, false_positive_rate=args.fp_rate)
    bf.save(args.file)
    stats = bf.stats()
    _emit(args, {"file": args.file, **stats},
          [f"created {args.file}: {stats['counters']} counters, {stats['hash_functions']} hashes, "
           f"{stats['memory_bytes']} bytes"])
    return 0


def cmd_add(args):
    bf = BloomFilter.load(args.file)
    items = _items(args)
    for item in items:
        bf.add(item)
    bf.save(args.file)
    _emit(args, {"file": args.file, "added": len(items), "items_added": bf.count},
          [f"added {len(items)} item(s); filter now holds {bf.count}"])
    return 0


def cmd_check(args):
    bf = BloomFilter.load(args.file)
    results = {item: bf.contains(item) for item in _items(args)}
    _emit(args, {"file": args.file,
                 "results": [{"item": k, "maybe_present": v} for k, v in results.items()]},
          [f"{'maybe' if v else 'absent'}\t{k}" for k, v in results.items()])
    return 0 if all(results.values()) else 1


def cmd_remove(args):
    bf = BloomFilter.load(args.file)
    results = {item: bf.remove(item) for item in _items(args)}
    bf.save(args.file)
    _emit(args, {"file": args.file,
                 "results": [{"item": k, "removed": v} for k, v in results.items()]},
          [f"{'removed' if v else 'absent'}\t{k}" for k, v in results.items()])
    return 0 if all(results.values()) else 1


def cmd_stats(args):
    stats = BloomFilter.load(args.file).stats()
    _emit(args, {"file": args.file, **stats}, [f"{k}: {v}" for k, v in stats.items()])
    return 0


def cmd_merge(args):
    if os.path.exists(args.output) and not args.force:
        print(f"error: {args.output} already exists (use --force to overwrite)", file=sys.stderr)
        return 2
    merged = BloomFilter.load(args.inputs[0])
    for path in args.inputs[1:]:
        merged = merged.merge(BloomFilter.load(path))
    merged.save(args.output)
    _emit(args, {"file": args.output, "inputs": args.inputs, **merged.stats()},
          [f"merged {len(args.inputs)} filters into {args.output}; holds {merged.count} items"])
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="bloom-filter",
                                     description="Persistent counting Bloom filter tool.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("demo", help="run a tiny in-memory example").set_defaults(func=cmd_demo)

    def with_items(p):
        p.add_argument("file")
        p.add_argument("items", nargs="*")
        p.add_argument("--stdin", action="store_true", help="also read one item per line from stdin")
        p.add_argument("--json", action="store_true", help="print a JSON report")

    p = sub.add_parser("create", help="create an empty filter file")
    p.add_argument("file")
    p.add_argument("--capacity", type=int, default=10_000)
    p.add_argument("--fp-rate", type=float, default=0.01)
    p.add_argument("--force", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_create)

    p = sub.add_parser("add", help="add items to a filter file")
    with_items(p)
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("check", help="test membership; exit 1 if any item is absent")
    with_items(p)
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("remove", help="remove items; exit 1 if any item was absent")
    with_items(p)
    p.set_defaults(func=cmd_remove)

    p = sub.add_parser("stats", help="show filter parameters and occupancy")
    p.add_argument("file")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("merge", help="union two or more compatible filters")
    p.add_argument("output")
    p.add_argument("inputs", nargs="+")
    p.add_argument("--force", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_merge)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (BloomFormatError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
