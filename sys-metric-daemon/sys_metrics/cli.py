import argparse
import sys
from .collector import MetricCollector
from .server import create_server

def main(argv=None):
    parser = argparse.ArgumentParser(prog="sys-metrics")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="print one sample and exit (the default)")
    mode.add_argument("--port", type=int, help="serve http://HOST:PORT/metrics until interrupted; 0 picks a free port")
    parser.add_argument("--host", default="127.0.0.1", help="address for --port (default: 127.0.0.1)")
    args = parser.parse_args(argv)
    collector = MetricCollector()
    try:
        if args.port is None:
            sys.stdout.write(collector.collect_prometheus_format())
            return 0
        server = create_server(collector, args.host, args.port)
    except (OSError, OverflowError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"Serving metrics on http://{args.host}:{server.server_address[1]}/metrics", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0

if __name__ == "__main__":
    sys.exit(main())
