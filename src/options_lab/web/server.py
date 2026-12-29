"""Serve the interface on this computer only, using the standard library."""
import argparse
import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from threading import Lock
from urllib.parse import parse_qsl, urlsplit

from ..brokers import BrokerError
from ..data import load_csv
from .api import Api

STATIC = {"/": ("index.html", "text/html"),
          "/style.css": ("style.css", "text/css"),
          "/app.js": ("app.js", "text/javascript"),
          "/icon.svg": ("icon.svg", "image/svg+xml")}
MAX_BODY = 10_000


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if not self._local():
            return
        if url.path in STATIC:
            name, mime = STATIC[url.path]
            body = files(__package__).joinpath("static", name).read_bytes()
            return self._send(200, body, f"{mime}; charset=utf-8")
        api = self.server.api
        routes = {"/api/backtest": api.backtest, "/api/option": api.option,
                  "/api/paper": api.paper}
        self._call(routes.get(url.path), dict(parse_qsl(url.query)))

    def do_POST(self):
        if not self._local():
            return
        # Browsers cannot send JSON to another site without its permission.
        if self.headers.get_content_type() != "application/json":
            return self._json(415, {"error": "send JSON"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 <= size <= MAX_BODY:
                return self._json(413, {"error": "request too large"})
            params = json.loads(self.rfile.read(size) or b"{}")
        except ValueError:
            return self._json(400, {"error": "invalid JSON"})
        if not isinstance(params, dict):
            return self._json(400, {"error": "expected a JSON object"})
        api = self.server.api
        routes = {"/api/paper/plan": api.plan, "/api/paper/submit": api.submit,
                  "/api/paper/reset": api.reset}
        self._call(routes.get(urlsplit(self.path).path), params)

    def _local(self):
        """Refuse other host names, so a website cannot reach this server through DNS."""
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 80:  # browsers leave out the default port
            allowed |= {"127.0.0.1", "localhost"}
        if self.headers.get("Host") in allowed:
            return True
        self._json(403, {"error": "open this page through 127.0.0.1"})
        return False

    def _call(self, function, params):
        if function is None:
            return self._json(404, {"error": "not found"})
        try:
            with self.server.lock:
                result = function(params)
        except (ValueError, BrokerError) as e:
            return self._json(400, {"error": str(e)})
        self._json(200, result)

    def _json(self, status, data):
        self._send(status, json.dumps(data).encode(), "application/json")

    def _send(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def make_server(port=8000, bars=None):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.api, server.lock = Api(bars), Lock()
    return server


def main(argv=None):
    p = argparse.ArgumentParser(description="Open the options-lab interface in a browser.")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--csv", help="file with date,close columns (default: synthetic prices)")
    p.add_argument("--no-browser", action="store_true", help="only print the address")
    a = p.parse_args(argv)
    try:
        server = make_server(a.port, load_csv(a.csv) if a.csv else None)
    except (OSError, ValueError) as e:
        raise SystemExit(f"error: {e}")
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"options-lab is running at {url} (press Ctrl+C to stop)")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
