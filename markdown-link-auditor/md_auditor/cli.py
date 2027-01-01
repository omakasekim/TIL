import argparse, sys
from pathlib import Path
from .auditor import MarkdownLinkAuditor

def main(argv=None):
    parser = argparse.ArgumentParser(prog="md-audit")
    parser.add_argument("path", help="Markdown file or directory to audit")
    args = parser.parse_args(argv)
    auditor = MarkdownLinkAuditor()
    p = Path(args.path)
    if not p.exists():
        print(f"error: {p} does not exist", file=sys.stderr)
        return 2
    files = [p] if p.is_file() else auditor.markdown_files(p)
    if not files:
        print(f"error: no Markdown files in {p}", file=sys.stderr)
        return 2
    root = None if p.is_file() else p
    total_broken = 0
    for f in files:
        for item in auditor.audit_file(f, root_dir=root):
            total_broken += 1
            print(f"{item.source_file}:{item.line_number} -> {item.target_link} ({item.reason})")
    if total_broken > 0:
        print(f"\nTotal broken links: {total_broken}")
        return 1
    print("All internal links and anchors valid.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
