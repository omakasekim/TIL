import threading
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from .collector import MetricCollector

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

def create_server(collector: MetricCollector, host: str = "127.0.0.1", port: int = 0) -> HTTPServer:
    """
    Binds an HTTP server whose /metrics page takes one new sample for each GET.
    The caller runs serve_forever() and server_close().
    """
    lock = threading.Lock()  # a sample updates the running statistics

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status: int, text: str, content_type: str = "text/plain; charset=utf-8"):
            payload = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if self.path.split("?")[0] != "/metrics":
                self._reply(404, "metrics are at /metrics\n")
                return
            try:
                with lock:
                    text = collector.collect_prometheus_format()
            except OSError as exc:
                self._reply(500, f"error: {exc}\n")
                return
            self._reply(200, text, CONTENT_TYPE)

        def log_message(self, format, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)
