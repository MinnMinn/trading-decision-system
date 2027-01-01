"""A read-only page for this machine: two addresses, nothing else."""
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .document import combined

PORT = 8787
PAGE = Path(__file__).parent / "index.html"
_RULES = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; "
          "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class _Handler(BaseHTTPRequestHandler):
    folder = None

    def do_GET(self):
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            self._send(403, "text/plain", b"only from this machine")
        elif self.path == "/":
            self._send(200, "text/html", PAGE.read_bytes())
        elif self.path.split("?")[0] == "/data.json":
            self._send(200, "application/json", json.dumps(combined(self.folder, time.time()), ensure_ascii=False).encode())
        else:
            self._send(404, "text/plain", b"nothing here")

    def _send(self, code, kind, body):
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", _RULES)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def make_server(folder, port=PORT):
    return ThreadingHTTPServer(("127.0.0.1", port), type("Handler", (_Handler,), {"folder": Path(folder)}))
