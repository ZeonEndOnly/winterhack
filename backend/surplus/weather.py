"""Is tonight a cold night? Open-Meteo (free, no key) when reachable; otherwise unknown, and we say so."""
from __future__ import annotations

import json
import os
import urllib.request

COLD_NIGHT_C = float(os.environ.get("SURPLUS_COLD_NIGHT_C", "10"))


def tonight_min_c(lat: float, lon: float, timeout: float = 4.0) -> dict:
    """Forecast minimum temperature for tonight. SURPLUS_FAKE_MIN_C overrides it for demos (labelled)."""
    fake = os.environ.get("SURPLUS_FAKE_MIN_C")
    if fake is not None:
        return {"min_c": float(fake), "source": "demo override", "fetched_at": None}
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat:.4f}&longitude={lon:.4f}"
           "&daily=temperature_2m_min&timezone=Asia%2FKolkata&forecast_days=2")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 (fixed https host)
            d = json.load(r)
        from .clock import iso, now
        return {"min_c": float(min(d["daily"]["temperature_2m_min"][:2])), "source": "Open-Meteo forecast",
                "fetched_at": iso(now())}
    except Exception:  # noqa: BLE001
        return {"min_c": None, "source": "unavailable", "fetched_at": None}


def cold_night(lat: float, lon: float) -> dict:
    t = tonight_min_c(lat, lon)
    cold = t["min_c"] is not None and t["min_c"] <= COLD_NIGHT_C
    return {**t, "cold": cold, "threshold_c": COLD_NIGHT_C}
