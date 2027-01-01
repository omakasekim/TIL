import contextlib
import http.client
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from api_mock.cli import main as cli_main
from api_mock.server import DynamicRouter, MockServer

ROOT = Path(__file__).resolve().parent.parent


class TestRouter(unittest.TestCase):
    def test_text_outside_braces_is_literal(self):
        router = DynamicRouter()
        router.add_route("/v1.0/a+b", {})
        self.assertIsNotNone(router.resolve("/v1.0/a+b?x=1"))
        self.assertIsNone(router.resolve("/v1z0/aab"))

    def test_quantifier_braces_in_parameter_regex(self):
        router = DynamicRouter()
        router.add_route("/year/{y:[0-9]{4}}/{rest}", {})
        self.assertEqual(router.resolve("/year/2024/x").path_params, {"y": "2024", "rest": "x"})
        self.assertIsNone(router.resolve("/year/24/x"))

    def test_groups_in_parameter_regex_do_not_shift_values(self):
        router = DynamicRouter()
        router.add_route("/{kind:(cat|dog)s}/{id}", {})
        self.assertEqual(router.resolve("/cats/7").path_params, {"kind": "cats", "id": "7"})

    def test_bad_routes(self):
        for route in ("/x/{id:[0-9]+", "/x/{id:(}"):
            with self.subTest(route=route), self.assertRaises(ValueError):
                DynamicRouter().add_route(route, {})


class TestHttp(unittest.TestCase):
    def serve(self, routes, **kw):
        httpd = MockServer(routes, port=0, **kw).create_server()
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()

        def stop():
            httpd.shutdown()
            thread.join()
            httpd.server_close()
        self.addCleanup(stop)
        return httpd.server_address[1]

    def fetch(self, port, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            conn.request(method, path, body)
            resp = conn.getresponse()
            return resp.status, dict(resp.getheaders()), resp.read()
        finally:
            conn.close()

    def test_status_headers_and_body(self):
        port = self.serve({"/a": {"status": 201, "headers": {"X-Trace": "t1", "content-type": "application/hal+json"},
                                  "body": {"ok": True}}})
        status, headers, body = self.fetch(port, "GET", "/a")
        self.assertEqual((status, headers["X-Trace"], json.loads(body)), (201, "t1", {"ok": True}))
        self.assertEqual(headers["content-type"], "application/hal+json")
        self.assertNotIn("Content-Type", headers)
        self.assertEqual(self.fetch(port, "GET", "/nope")[0], 404)

    def test_all_methods(self):
        port = self.serve({"/a": {"body": [1]}})
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            with self.subTest(method=method):
                status, _, body = self.fetch(port, method, "/a")
                self.assertEqual((status, body), (200, b"[1]"))
        status, headers, body = self.fetch(port, "HEAD", "/a")
        self.assertEqual((status, headers["Content-Length"], body), (200, "3", b""))

    def test_no_content_has_no_body(self):
        port = self.serve({"/a": {"status": 204}})
        with socket.create_connection(("127.0.0.1", port), timeout=3) as s:
            s.sendall(b"DELETE /a HTTP/1.0\r\n\r\n")
            raw = b"".join(iter(lambda: s.recv(4096), b""))
        self.assertTrue(raw.startswith(b"HTTP/1.0 204 "))
        self.assertTrue(raw.endswith(b"\r\n\r\n"))

    def test_large_request_body_is_read(self):
        port = self.serve({"/a": {"body": "done"}})
        self.assertEqual(self.fetch(port, "POST", "/a", b"x" * 3_000_000)[2], b'"done"')

    def test_idle_connection_does_not_block_others(self):
        port = self.serve({"/a": {}})
        with socket.create_connection(("127.0.0.1", port)):
            self.assertEqual(self.fetch(port, "GET", "/a")[0], 200)

    def test_path_parameters_fill_the_body(self):
        port = self.serve({"/users/{id}": {"body": {"id": "{id}", "links": ["/u/{id}", "{other}"], "n": 1}}})
        self.assertEqual(json.loads(self.fetch(port, "GET", "/users/a%20b")[2]),
                         {"id": "a b", "links": ["/u/a b", "{other}"], "n": 1})

    def test_chaos(self):
        port = self.serve({"/a": {}}, chaos_fail_rate=1.0)
        self.assertEqual(self.fetch(port, "GET", "/a")[0], 500)


class TestCli(unittest.TestCase):
    def serve_cli(self, routes):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        proc = subprocess.Popen([sys.executable, "-W", "error", "-m", "api_mock.cli", "--port", "0", "--routes", routes],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        try:
            line = proc.stdout.readline()
            self.assertRegex(line, r"^Serving mock on http://127\.0\.0\.1:[0-9]+$")
            conn = http.client.HTTPConnection("127.0.0.1", int(line.rsplit(":", 1)[1]), timeout=3)
            conn.request("GET", "/api/v1/health")
            body = conn.getresponse().read()
            conn.close()
            proc.send_signal(signal.SIGINT)
            _, err = proc.communicate(timeout=5)
            self.assertEqual((proc.returncode, err), (0, ""))
            return body
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()

    def test_serves_inline_and_file_routes(self):
        routes = '{"/api/v1/health": {"status": 200, "body": {"status": "healthy"}}}'
        self.assertEqual(self.serve_cli(routes), b'{"status": "healthy"}')
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "routes.json")
            Path(path).write_text(routes, encoding="utf-8")
            self.assertEqual(self.serve_cli(path), b'{"status": "healthy"}')

    def test_bad_input_exits_two(self):
        for routes in ("{not json", "missing-file.json", '{"/a": {"status": 99}}', '{"/a": {"status": "200"}}',
                       '{"/a": 5}', '{"a": {}}', '{"/a": {"headers": {"X": "1\\r\\nY: 2"}}}',
                       '{"/a": {"headers": {"X": "\u20ac"}}}'):
            with self.subTest(routes=routes):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(cli_main(["--port", "0", "--routes", routes]), 2)
                self.assertTrue(err.getvalue().startswith("error: "))

    def test_installed_command(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('[project.scripts]\napi-mock = "api_mock.cli:main"\n', text)


if __name__ == "__main__":
    unittest.main()
