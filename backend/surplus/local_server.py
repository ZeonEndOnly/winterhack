"""Run the whole product locally with no AWS account: python -m surplus.local_server  (from backend/)."""
from __future__ import annotations

import base64
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .api import handler


class H(BaseHTTPRequestHandler):
    def _go(self, method: str):
        u = urlsplit(self.path)
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n).decode("utf-8") if n else ""
        r = handler({"requestContext": {"http": {"method": method}}, "rawPath": u.path, "body": body})
        data = base64.b64decode(r["body"]) if r.get("isBase64Encoded") else str(r["body"]).encode("utf-8")
        self.send_response(r["statusCode"])
        for k, v in r.get("headers", {}).items():
            self.send_header(k, v)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._go("GET")

    def do_POST(self):
        self._go("POST")

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.command, self.path))


def main():
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8000"))
    print(f"Shaadi Surplus running at http://localhost:{port}  (local mode: mock Vijayawada data, no AWS)")
    ThreadingHTTPServer((host, port), H).serve_forever()


if __name__ == "__main__":
    main()
