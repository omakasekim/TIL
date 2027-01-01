import argparse
import sys
from .helper import GitSquashHelper

def main(argv=None):
    parser = argparse.ArgumentParser(prog="git-squash")
    parser.add_argument("messages", nargs="+", help="Commit messages to combine")
    args = parser.parse_args(argv)
    try:
        summary = GitSquashHelper.summarize(args.messages)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print("=== Suggested Squashed Commit Message ===")
    print(summary.format_conventional_commit())
    return 0

if __name__ == "__main__":
    sys.exit(main())
