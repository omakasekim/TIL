import argparse, sys
from pathlib import Path
from .checker import EnvDriftChecker

def main(argv=None):
    parser = argparse.ArgumentParser(prog="env-drift")
    parser.add_argument("--example", required=True)
    parser.add_argument("--target", required=True)
    args = parser.parse_args(argv)
    try:
        rep = EnvDriftChecker.compare(Path(args.example), Path(args.target))
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if rep.missing_in_target:
        print(f"Missing in target ({len(rep.missing_in_target)}): {', '.join(rep.missing_in_target)}")
    if rep.empty_in_target:
        print(f"Empty in target ({len(rep.empty_in_target)}): {', '.join(rep.empty_in_target)}")
    if rep.undocumented_in_target:
        print(f"Undocumented in template ({len(rep.undocumented_in_target)}): {', '.join(rep.undocumented_in_target)}")
    if rep.type_mismatches:
        changes = [f"{m.variable} ({m.expected_type.value} -> {m.actual_type.value})" for m in rep.type_mismatches]
        print(f"Type differs in target ({len(changes)}): {', '.join(changes)}")
    if rep.missing_in_target or rep.empty_in_target:
        return 1
    if not rep.undocumented_in_target and not rep.type_mismatches:
        print("Environment variables in sync.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
