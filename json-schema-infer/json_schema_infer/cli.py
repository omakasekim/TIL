import argparse, json, sys
from .infer import infer_schema

def main(argv=None):
    parser = argparse.ArgumentParser(prog="json-schema-infer")
    parser.add_argument("file", help="JSON file to infer schema from")
    parser.add_argument("--no-bounds", action="store_true", help="leave out minimum and maximum")
    args = parser.parse_args(argv)
    try:
        with open(args.file, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        text = json.dumps({
            "$schema": "http://json-schema.org/draft-07/schema#",
            **infer_schema(data, track_bounds=not args.no_bounds)
        }, indent=2)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"error: {args.file}: {exc}", file=sys.stderr)
        return 2
    print(text)
    return 0

if __name__ == "__main__":
    sys.exit(main())
