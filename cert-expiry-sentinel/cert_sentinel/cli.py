import argparse
import json
import sys
from typing import Tuple

from .checker import CertificateChecker, CertInfo, _error_info


def parse_target(item: str) -> Tuple[str, int]:
    """Splits "host", "host:port", "[v6]:port", "[v6]" or a bare IPv6 address."""
    item = item.strip()
    if item.startswith("["):
        host, sep, rest = item[1:].partition("]")
        if not sep or not host:
            raise ValueError(f"unterminated IPv6 literal in {item!r}")
        if not rest:
            return host, 443
        if not rest.startswith(":"):
            raise ValueError(f"unexpected text after IPv6 literal in {item!r}")
        port_str = rest[1:]
    elif item.count(":") > 1:
        return item, 443
    elif ":" in item:
        host, port_str = item.split(":", 1)
    else:
        host, port_str = item, "443"
    if not host:
        raise ValueError(f"missing host in {item!r}")
    if not port_str.isascii() or not port_str.isdigit() or not 1 <= int(port_str) <= 65535:
        raise ValueError(f"invalid port {port_str!r} in {item!r}")
    return host, int(port_str)


def _label(info: CertInfo) -> str:
    if info.port == 0:
        return info.hostname
    host = f"[{info.hostname}]" if ":" in info.hostname else info.hostname
    return f"{host}:{info.port}"


def _clean(text: str) -> str:
    """Certificate text as one harmless line: control characters are shown as escapes."""
    return "".join(c if c.isprintable() else c.encode("unicode_escape", "backslashreplace").decode("ascii")
                   for c in text)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="cert-expiry-sentinel",
        description="X.509 TLS certificate sentinel with ASN.1 DER parser",
    )
    parser.add_argument("hosts", nargs="*", help="Hostnames to check (e.g., example.com:443 or google.com)")
    parser.add_argument("--warn-days", type=int, default=30, help="Days threshold for expiry warning (default: 30)")
    parser.add_argument("--timeout", type=float, default=5.0, help="Connection timeout in seconds")
    parser.add_argument("--file", action="append", default=[], metavar="PATH",
                        help="inspect a PEM bundle (leaf first) or DER certificate file; repeatable")
    parser.add_argument("--hostname", help="with --file: also check that the certificate covers this name")
    parser.add_argument("--cafile", help="trust only the CA certificates in this PEM file")
    parser.add_argument("--json", action="store_true", help="print a JSON array instead of a table")

    args = parser.parse_args(argv)
    if not args.hosts and not args.file:
        parser.error("give at least one host or --file")
    try:
        checker = CertificateChecker(timeout=args.timeout, cafile=args.cafile)
    except OSError as exc:  # missing file, or no certificate in it
        parser.error(f"cannot use --cafile {args.cafile}: {exc}")

    results = []
    for item in args.hosts:
        try:
            host, port = parse_target(item)
        except ValueError as exc:
            results.append(_error_info(item, 0, str(exc)))
            continue
        results.append(checker.check_host(host, port))
    for path in args.file:
        results.append(checker.check_file(path, hostname=args.hostname))

    has_warnings = any(info.status(args.warn_days) != "OK" for info in results)

    if args.json:
        print(json.dumps([info.to_dict(args.warn_days) for info in results], indent=2))
        return 1 if has_warnings else 0

    print(f"{'Host':<30} {'Status':<10} {'Days Left':<12} {'Common Name':<25} {'Expires On'}")
    print("-" * 95)
    for info in results:
        if info.error:
            print(f"{_label(info):<30} {'ERROR':<10} {'N/A':<12} {'N/A':<25} {_clean(info.error)}")
            continue
        status = info.status(args.warn_days)
        exp_str = info.not_after.strftime("%Y-%m-%d %H:%M UTC")
        print(f"{_label(info):<30} {status:<10} {str(info.days_remaining) + 'd':<12} "
              f"{_clean(info.common_name)[:24]:<25} {exp_str}")
        notes = []
        if info.verify_error:
            notes.append(f"verification failed: {info.verify_error}")
        if info.hostname_match is False:
            notes.append("certificate does not cover the requested hostname")
        if info.chain_days_remaining is not None and info.chain_days_remaining < info.days_remaining:
            notes.append(f"chain expires sooner: {info.chain_days_remaining}d "
                         f"({info.chain_not_after:%Y-%m-%d})")
        notes.extend(info.chain_issues)
        for note in notes:
            print(f"    - {_clean(note)}")

    return 1 if has_warnings else 0


if __name__ == "__main__":
    sys.exit(main())
