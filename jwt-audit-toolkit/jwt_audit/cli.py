import argparse, json, sys
from .auditor import JWTAuditor

def main(argv=None):
    parser = argparse.ArgumentParser(prog="jwt-audit")
    parser.add_argument("token")
    args = parser.parse_args(argv)
    try:
        jwt = JWTAuditor.inspect(args.token)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print("=== JWT Header ===")
    print(json.dumps(jwt.header, indent=2))
    print("\n=== JWT Payload ===")
    print(json.dumps(jwt.payload, indent=2))
    print(f"\nExpired: {jwt.is_expired}")
    print(f"None Algorithm Flaw: {jwt.is_none_algorithm}")
    print(f"Findings: {len(jwt.findings)}")
    for f in jwt.findings:
        print(f"  [{f.severity.value}] {f.title}: {f.description}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
