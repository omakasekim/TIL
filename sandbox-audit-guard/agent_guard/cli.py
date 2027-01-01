import argparse
import sys
from pathlib import Path

from .integrity import IntegrityChain
from .scanner import TranscriptScanner


def _read(name, errors):
    try:
        # newline="": line ends are part of what is checked.
        with open(name, encoding="utf-8", errors=errors, newline="") as handle:
            return handle.read()
    except FileNotFoundError:
        print(f"Error: File '{name}' not found.", file=sys.stderr)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"Error: Cannot read '{name}': {exc}", file=sys.stderr)
    sys.exit(1)


def cmd_scan(args):
    file_path = Path(args.file)
    content = _read(args.file, "replace")
    scanner = TranscriptScanner()

    if file_path.suffix.lower() == ".jsonl":
        findings = scanner.scan_jsonl(content)
    else:
        findings = scanner.scan_text(content)

    if args.output:
        report = scanner.generate_markdown_report(findings, target_name=file_path.name)
        try:
            Path(args.output).write_text(report, encoding="utf-8")
        except OSError as exc:
            print(f"Error: Cannot write '{args.output}': {exc}", file=sys.stderr)
            sys.exit(1)
        print(f"Report written to '{args.output}'.")
    else:
        print(f"=== Scan Results for {file_path.name} ===")
        print(f"Total Policy Findings: {len(findings)}\n")
        for f in findings:
            loc = f"Line {f.line_number}: " if f.line_number else ""
            print(f"[{f.severity.value}] {loc}{f.title} ({f.rule_id})")
            print(f"  Snippet: {f.snippet}")
            print(f"  Remediation: {f.recommendation}\n")

    if any(f.severity.value in ["HIGH", "CRITICAL"] for f in findings):
        sys.exit(2)


def cmd_verify(args):
    content = _read(args.file, "strict")
    root = None
    try:
        chain = IntegrityChain.load_jsonl(content, secret_key=args.key)
        valid, reason = chain.verify_chain()
        if not chain.records:
            valid, reason = False, "The file holds no records."
    except ValueError as exc:
        valid, reason = False, str(exc)
    if valid:
        root = chain.merkle_tree().root
        if args.root is not None and root != args.root.strip().lower():
            valid, reason = False, f"Merkle root is {root}, expected {args.root}"

    if valid:
        print(f"Integrity Verified: Chain of {len(chain.records)} tool-call records is consistent.")
        print(f"Merkle Root: {root}")
        if args.key is None and args.root is None:
            print("Note: without --key or --root this does not show that the log was not rewritten as a whole.")
        elif args.root is None:
            print("Note: compare the Merkle root with a stored one (--root) to notice records cut from the end.")
    else:
        print(f"FAILED: Integrity violation detected! {reason}", file=sys.stderr)
        sys.exit(1)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="agent-guard",
        description="Agent Sandbox Egress and Tool-Call Integrity Monitor",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # scan command
    p_scan = subparsers.add_parser("scan", help="Scan transcripts or shell logs for covert egress and sandbox escapes")
    p_scan.add_argument("file", help="Path to transcript or log file (.txt, .log, .jsonl)")
    p_scan.add_argument("-o", "--output", help="Path to write Markdown audit report")
    p_scan.set_defaults(func=cmd_scan)

    # verify command
    p_verify = subparsers.add_parser("verify", help="Verify cryptographic integrity of tool-call hash chain")
    p_verify.add_argument("file", help="Path to tool-call record JSONL file")
    p_verify.add_argument("--key", help="HMAC secret key used by supervisory monitor", default=None)
    p_verify.add_argument("--root", help="Merkle root the log must have, as printed by an earlier run", default=None)
    p_verify.set_defaults(func=cmd_verify)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
