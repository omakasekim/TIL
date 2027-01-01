import json
import random
import re
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote

@dataclass
class RouteMatch:
    handler: Dict[str, Any]
    path_params: Dict[str, str]

class DynamicRouter:
    """
    Regex-compiled dynamic URL route matching with typed path parameters.
    Supports routes like '/api/v1/users/{id:[0-9]+}/items/{slug:[a-z-]+}'.
    Everything outside the braces is matched literally.
    """
    PARAM_START = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(:|\})")

    def __init__(self):
        self.routes: List[Tuple[re.Pattern, List[str], Dict[str, Any]]] = []

    @staticmethod
    def _closing_brace(text: str, start: int) -> int:
        """Index of the brace that ends a parameter whose regex begins at start,
        skipping escapes and balanced quantifier braces such as [0-9]{4}."""
        depth = 0
        i = start
        while i < len(text):
            c = text[i]
            if c == "\\":
                i += 1
            elif c == "{":
                depth += 1
            elif c == "}":
                if depth == 0:
                    return i
                depth -= 1
            i += 1
        raise ValueError(f"unclosed path parameter in route {text!r}")

    def add_route(self, pattern_str: str, spec: Dict[str, Any]):
        param_names: List[str] = []
        parts: List[str] = []
        pos = 0
        while True:
            m = self.PARAM_START.search(pattern_str, pos)
            if not m:
                parts.append(re.escape(pattern_str[pos:]))
                break
            parts.append(re.escape(pattern_str[pos:m.start()]))
            custom_re = "[^/]+"
            end = m.end()
            if m.group(2) == ":":
                close = self._closing_brace(pattern_str, m.end())
                custom_re = pattern_str[m.end():close] or custom_re
                end = close + 1
            # Named groups keep the values aligned when custom_re has groups of its own.
            parts.append(f"(?P<p{len(param_names)}>{custom_re})")
            param_names.append(m.group(1))
            pos = end

        try:
            compiled = re.compile("".join(parts))
        except re.error as exc:
            raise ValueError(f"invalid regex in route {pattern_str!r}: {exc}") from exc
        self.routes.append((compiled, param_names, spec))

    def resolve(self, path: str) -> Optional[RouteMatch]:
        clean_path = path.split("?")[0]
        for pattern, param_names, spec in self.routes:
            m = pattern.fullmatch(clean_path)
            if m:
                extracted = {name: unquote(m.group(f"p{i}")) for i, name in enumerate(param_names)}
                return RouteMatch(handler=spec, path_params=extracted)
        return None

def _check_spec(route: str, spec: Any):
    if not route.startswith("/"):
        raise ValueError(f"route {route!r} must start with '/'")
    if not isinstance(spec, dict):
        raise ValueError(f"route {route!r}: the definition must be a JSON object")
    status = spec.get("status", 200)
    if isinstance(status, bool) or not isinstance(status, int) or not 200 <= status <= 599:
        raise ValueError(f"route {route!r}: status must be an integer from 200 to 599, not {status!r}")
    headers = spec.get("headers", {})
    if not isinstance(headers, dict):
        raise ValueError(f"route {route!r}: headers must be a JSON object")
    for name, value in headers.items():
        if re.search(r"[\r\n]", f"{name}{value}"):
            raise ValueError(f"route {route!r}: header {name!r} contains a line break")
        try:
            f"{name}{value}".encode("latin-1")
        except UnicodeEncodeError:
            raise ValueError(f"route {route!r}: header {name!r} has characters outside Latin-1") from None

def _fill(body: Any, params: Dict[str, str]) -> Any:
    """Replaces '{name}' in every string of body with the path parameter of that name."""
    if isinstance(body, str):
        return re.sub(r"\{(\w+)\}", lambda m: params.get(m.group(1), m.group(0)), body)
    if isinstance(body, list):
        return [_fill(x, params) for x in body]
    if isinstance(body, dict):
        return {k: _fill(v, params) for k, v in body.items()}
    return body

class MockServer:
    """
    API Mock Server with dynamic parameter routing, stochastic latency
    injection, and chaos engineering fault simulation.

    Each request sleeps for a time drawn from an exponential distribution
    with mean latency_mean_ms, and fails with status 500 with probability
    chaos_fail_rate. Both are off by default.
    """
    def __init__(
        self,
        routes: Dict[str, Dict[str, Any]],
        port: int = 8080,
        latency_mean_ms: float = 0.0,
        chaos_fail_rate: float = 0.0,
    ):
        if not isinstance(routes, dict):
            raise ValueError("routes must be a JSON object of path to definition")
        if not 0 <= port <= 65535:
            raise ValueError("port must be between 0 and 65535")
        if latency_mean_ms < 0:
            raise ValueError("latency_mean_ms must not be negative")
        if not 0.0 <= chaos_fail_rate <= 1.0:
            raise ValueError("chaos_fail_rate must be between 0 and 1")
        self.router = DynamicRouter()
        for route_path, spec in routes.items():
            _check_spec(route_path, spec)
            self.router.add_route(route_path, spec)
        self.port = port
        self.latency_mean_ms = latency_mean_ms
        self.chaos_fail_rate = chaos_fail_rate
        self.server: Optional[HTTPServer] = None

    def create_handler_class(self):
        router_ref = self.router
        lat_ms = self.latency_mean_ms
        chaos_p = self.chaos_fail_rate

        class Handler(BaseHTTPRequestHandler):
            def _discard_request_body(self):
                # Closing a socket with unread data resets the connection, and
                # the client may then never see the response.
                try:
                    left = int(self.headers.get("Content-Length", 0))
                except ValueError:
                    return
                while left > 0:
                    chunk = self.rfile.read(min(left, 65536))
                    if not chunk:
                        break
                    left -= len(chunk)

            def _reply(self, status: int, body: Any, extra_headers: Dict[str, Any]):
                payload = b"" if status in (204, 304) else json.dumps(body).encode("utf-8")
                headers: Dict[str, Tuple[str, str]] = {}
                if status not in (204, 304):
                    headers["content-type"] = ("Content-Type", "application/json")
                    headers["content-length"] = ("Content-Length", str(len(payload)))
                for name, value in extra_headers.items():
                    headers[name.lower()] = (name, str(value))
                self.send_response(status)
                for name, value in headers.values():
                    self.send_header(name, value)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(payload)

            def _handle_request(self):
                self._discard_request_body()
                if lat_ms > 0:
                    time.sleep(random.expovariate(1.0 / lat_ms) / 1000.0)

                if chaos_p > 0 and random.random() < chaos_p:
                    self._reply(500, {"error": "Chaos engineering injected 500 error"}, {})
                    return

                matched = router_ref.resolve(self.path)
                if matched:
                    spec = matched.handler
                    body = _fill(spec.get("body", {}), matched.path_params)
                    self._reply(spec.get("status", 200), body, spec.get("headers", {}))
                else:
                    self._reply(404, {"error": "Route not found"}, {})

            # A route answers every method in the same way.
            do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _handle_request

            def log_message(self, format, *args):
                pass

        return Handler

    def create_server(self) -> HTTPServer:
        """Binds the port. The caller runs serve_forever() and server_close()."""
        handler_cls = self.create_handler_class()
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), handler_cls)
        return self.server

    def run(self):
        """Serves until interrupted."""
        server = self.server or self.create_server()
        try:
            server.serve_forever()
        finally:
            server.server_close()
            self.server = None
