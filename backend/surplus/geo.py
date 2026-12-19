"""Distances and travel times. Amazon Location Service when configured, otherwise a labelled estimate."""
from __future__ import annotations

import math
import os

CITY_SPEED_KMH = 22.0       # late-night city traffic, two-wheeler or car (assumption, shown as "estimate")
DETOUR = 1.35               # straight line -> road distance
HANDOVER_MIN = 10           # loading at the venue + handing over at the shelter


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    (la1, lo1), (la2, lo2) = a, b
    p1, p2 = math.radians(la1), math.radians(la2)
    dp, dl = p2 - p1, math.radians(lo2 - lo1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def _location_route(a, b) -> dict | None:
    """Amazon Location Service (geo-routes, no resource needed). Returns None if not configured or failing."""
    if os.environ.get("SURPLUS_USE_LOCATION") != "1":
        return None
    try:
        import boto3
        c = boto3.client("geo-routes")
        r = c.calculate_routes(Origin=[a[1], a[0]], Destination=[b[1], b[0]], TravelMode="Car",
                               LegGeometryFormat="Simple")
        s = r["Routes"][0]["Summary"]
        return {"km": s["Distance"] / 1000.0, "minutes": s["Duration"] / 60.0, "source": "Amazon Location Service"}
    except Exception:  # noqa: BLE001  (fall back to the estimate, and say so)
        return None


def travel(a: tuple[float, float], b: tuple[float, float]) -> dict:
    """Road distance and drive time from a to b, with where the number came from."""
    r = _location_route(a, b)
    if r:
        return {**r, "minutes": round(r["minutes"], 1), "km": round(r["km"], 2)}
    km = haversine_km(a, b) * DETOUR
    return {"km": round(km, 2), "minutes": round(km / CITY_SPEED_KMH * 60, 1), "source": "estimate (straight line x1.35, 22 km/h)"}
