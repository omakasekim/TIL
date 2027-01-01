import argparse
import sys
from .trie import RadixTrie

def main(argv=None):
    parser = argparse.ArgumentParser(prog="cidr-trie")
    parser.add_argument("--rule", action="append", required=True, help="CIDR rule e.g. 10.0.0.0/8=PRIVATE")
    parser.add_argument("ip", help="IP address to lookup")
    args = parser.parse_args(argv)

    trie = RadixTrie()
    try:
        for r in args.rule:
            cidr, sep, val = r.partition("=")
            trie.insert(cidr, val if sep else True)
        match = trie.find_longest_prefix(args.ip)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"{args.ip} -> {match}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
