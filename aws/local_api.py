"""Run the Lambda API on your laptop (no AWS account needed): replay mode for demos and tests.

  python aws/local_api.py            # serves http://localhost:8787 from artifacts/api_bundle.json
  set GRID_DNA_API_URL=http://localhost:8787 and start the dashboard to use it
Bedrock is not called locally; briefs use the fixed template (and say so).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent


def serve(bundle: Path, port: int) -> ThreadingHTTPServer:
    os.environ["LOCAL_BUNDLE"] = str(bundle)
    os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")
    sys.path[:0] = [str(ROOT), str(ROOT / "aws" / "lambda_src")]
    import app  # noqa: PLC0415

    class H(BaseHTTPRequestHandler):
        def _go(self, method):
            u = urlparse(self.path)
            n = int(self.headers.get("content-length") or 0)
            ev = {"rawPath": u.path, "requestContext": {"http": {"method": method}, "stage": "$default"},
                  "body": self.rfile.read(n).decode() if n else None,
                  "queryStringParameters": dict(p.split("=", 1) for p in u.query.split("&") if "=" in p) or None}
            r = app.handler(ev, None)
            self.send_response(r["statusCode"])
            for k, v in r["headers"].items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(r["body"].encode())

        def do_GET(self):
            self._go("GET")

        def do_POST(self):
            self._go("POST")

        def log_message(self, *a):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), H)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default=str(ROOT / "artifacts" / "api_bundle.json"))
    ap.add_argument("--port", type=int, default=8787)
    a = ap.parse_args()
    if not Path(a.bundle).exists():
        sys.path.insert(0, str(ROOT))
        from aws.export_bundle import build
        Path(a.bundle).write_text(json.dumps(build(Path(a.bundle).parent), ensure_ascii=False))
    print(f"Local GRID DNA API on http://localhost:{a.port}")
    serve(Path(a.bundle), a.port).serve_forever()
