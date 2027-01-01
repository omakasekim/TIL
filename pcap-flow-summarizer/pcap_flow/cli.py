import argparse
import sys
from .parser import FlowSummarizer

def _endpoint(ip, port):
    return f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"

def main(argv=None):
    parser = argparse.ArgumentParser(prog="pcap-flow")
    parser.add_argument("pcap_file", help="Path to pcap file")
    args = parser.parse_args(argv)
    try:
        summary = FlowSummarizer.scan(args.pcap_file)
    except (OSError, ValueError) as exc:
        print(f"error: {args.pcap_file}: {exc}", file=sys.stderr)
        return 2
    print(f"{'Endpoint A':<25} {'Endpoint B':<25} {'Proto':<8} {'Packets':<10} {'Bytes':<10} "
          f"{'State':<13} {'Mean IAT':<14} {'Var IAT'}")
    print("-" * 120)
    for (src_ip, dst_ip, src_p, dst_p, proto), st in summary.flows.items():
        state = st.tcp_state.value if proto == "TCP" else "-"
        print(f"{_endpoint(src_ip, src_p):<25} {_endpoint(dst_ip, dst_p):<25} {proto:<8} "
              f"{st.packet_count:<10} {st.total_bytes:<10} {state:<13} "
              f"{f'{st.mean_iat():.9f}s':<14} {st.variance_iat():.3e}")
    if summary.skipped_count:
        print(f"Skipped {summary.skipped_count} of {summary.packet_count} packets (not IPv4 or IPv6).")
    if summary.is_truncated:
        print(f"warning: {args.pcap_file}: the file ends in the middle of a packet", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
