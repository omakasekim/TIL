# api-mock-server

Declarative zero-config HTTP mock server driven by JSON route schemas.

## Overview

When developing microservices, frontend applications, or agentic workflows, external APIs may be unavailable, rate-limited, or unstable. `api-mock-server` runs a local HTTP mock server driven by a declarative JSON routing specification.

## Features

- Pure Standard Library: Built on Python's `http.server` without external frameworks (like Flask or FastAPI).
- JSON Declarative Routing: Define status codes, response headers, and JSON response bodies in a single file, or inline on the command line.
- Path Parameters: `/users/{id}` or `/users/{id:[0-9]+}`; `{id}` inside a body string is replaced by the value from the URL.
- Fast Local Mocking: Binds to `127.0.0.1` only and answers requests concurrently, for automated integration testing.

## Installation

```bash
git clone https://gitlab.com/jk9576/api-mock-server.git
cd api-mock-server
pip install -e .
```

## CLI Usage

```bash
api-mock --port 8080 --routes '{"/api/v1/health": {"status": 200, "body": {"status": "healthy"}}}'
```

Query the endpoint in another terminal:

```bash
curl http://127.0.0.1:8080/api/v1/health
```

Output:

```json
{"status": "healthy"}
```

`--routes` takes inline JSON (text that starts with `{`) or the path of a JSON file. `--port 0` picks a free port and prints it. Ctrl+C stops the server with exit status 0; bad routes or a port in use print `error: ...` and exit with status 2.

Each route is an object with optional `status` (200 to 599, default 200), `headers` and `body` (any JSON value, default `{}`). A route answers every HTTP method in the same way; the first route that matches wins, and an unknown path gets 404.

```json
{
  "/v1/users/{id:[0-9]+}": {
    "status": 200,
    "headers": {"X-Request-Id": "demo"},
    "body": {"id": "{id}", "username": "alice"}
  }
}
```

## Python API Usage

```python
from api_mock.server import MockServer

routes = {
    "/v1/users": {
        "status": 200,
        "body": [{"id": 1, "username": "alice"}, {"id": 2, "username": "bob"}]
    }
}

server = MockServer(routes, port=9000)
server.run()  # serves until interrupted
```

In a test, call `httpd = server.create_server()` and run `httpd.serve_forever()` in a thread. `MockServer(..., latency_mean_ms=50, chaos_fail_rate=0.1)` adds a random delay with a 50 ms mean (exponential distribution) and answers about one request in ten with status 500.

## Running Tests

```bash
python -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
