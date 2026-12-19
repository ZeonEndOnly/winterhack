"""Thin client for the GRID DNA API on AWS. Disabled (returns None) when GRID_DNA_API_URL is not set."""
from __future__ import annotations

import json
import os
import time
import urllib.request


def base_url() -> str | None:
    u = os.environ.get("GRID_DNA_API_URL", "").strip().rstrip("/")
    return u or None


def call(method: str, path: str, body: dict | None = None, timeout: float = 40) -> tuple[dict | None, float, str | None]:
    """Returns (json, milliseconds, error)."""
    u = base_url()
    if not u:
        return None, 0.0, "API not configured"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(u + path, data=data, method=method, headers={"content-type": "application/json"})
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read()), (time.perf_counter() - t) * 1000, None
    except Exception as e:  # noqa: BLE001
        return None, (time.perf_counter() - t) * 1000, f"{type(e).__name__}: {e}"
