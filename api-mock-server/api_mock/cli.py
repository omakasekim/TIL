import argparse, json, sys
from .server import MockServer

def load_routes(text):
    """Reads routes from inline JSON (text that starts with '{') or from a JSON file."""
    if not text.lstrip().startswith("{"):
        with open(text, encoding="utf-8-sig") as f:
            text = f.read()
    return json.loads(text)

def main(argv=None):
    parser = argparse.ArgumentParser(prog="api-mock")
    parser.add_argument("--port", type=int, default=8080, help="port on 127.0.0.1; 0 picks a free one")
    parser.add_argument("--routes", default='{"/health": {"status": 200, "body": {"status": "ok"}}}',
                        help="inline JSON, or the path of a JSON file")
    args = parser.parse_args(argv)
    try:
        mock = MockServer(load_routes(args.routes), args.port)
        httpd = mock.create_server()
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"Serving mock on http://127.0.0.1:{httpd.server_address[1]}", flush=True)
    try:
        mock.run()
    except KeyboardInterrupt:
        pass
    return 0

if __name__ == "__main__":
    sys.exit(main())
