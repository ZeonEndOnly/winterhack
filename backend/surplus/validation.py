"""Checks on what the caterer sends. Anything wrong becomes a BadRequest with a message people can act on."""
from __future__ import annotations

from datetime import timedelta

from .core.clock import iso, now, parse
from .core.rules import looks_nonveg
from .errors import BadRequest

MAX_DISHES = 12
MAX_SERVINGS = 1500


def clean_dishes(dishes) -> list[dict]:
    if not isinstance(dishes, list) or not dishes:
        raise BadRequest("Add at least one dish.")
    if len(dishes) > MAX_DISHES:
        raise BadRequest(f"At most {MAX_DISHES} dishes per post.")
    out, t = [], now()
    for d in dishes:
        if not isinstance(d, dict):
            raise BadRequest("Each dish must be an object with a name, servings and cooking time.")
        name = str(d.get("name", "")).strip()[:60]
        if not name:
            raise BadRequest("Every dish needs a name.")
        try:
            servings = int(d.get("servings", 0))
        except (TypeError, ValueError, OverflowError):
            raise BadRequest(f"Servings for {name} must be a number.") from None
        if not 1 <= servings <= MAX_SERVINGS:
            raise BadRequest(f"Servings for {name} must be between 1 and {MAX_SERVINGS}.")
        try:
            cooked = parse(d["cooked_at"])
            off = parse(d["off_heat_at"]) if d.get("kept_hot") and d.get("off_heat_at") else None
        except (KeyError, ValueError, OverflowError):
            raise BadRequest(f"Tell us when {name} was cooked.") from None
        if cooked > t + timedelta(minutes=10) or (off and off > t + timedelta(minutes=10)):
            raise BadRequest(f"The time for {name} is in the future.")
        if off and off < cooked:
            raise BadRequest(f"{name}: it can't leave the heat before it was cooked.")
        veg = d.get("veg")
        if not isinstance(veg, bool):
            raise BadRequest(f"Say whether {name} is veg or non-veg.")
        if veg and looks_nonveg(name):
            veg = False                      # fail safe: never send meat, fish or egg to a veg-only place
        out.append({"name": name, "veg": veg, "servings": servings,
                    "cooked_at": iso(cooked), "kept_hot": bool(d.get("kept_hot")),
                    "off_heat_at": iso(off) if off else None,
                    "estimated_by": str(d.get("estimated_by") or "caterer")[:40]})
    return out


def clean_venue(v) -> dict:
    try:
        lat, lon = float(v["lat"]), float(v["lon"])
    except (KeyError, TypeError, ValueError):
        raise BadRequest("Venue location is missing.") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise BadRequest("Venue location is not valid.")
    return {"name": str(v.get("name", "Venue"))[:80], "address": str(v.get("address", ""))[:160], "lat": lat, "lon": lon}


def clean_donor(d) -> dict:
    """The form sends {"name": ...}; a plain string is accepted too."""
    name = d.get("name") if isinstance(d, dict) else d
    return {"name": (str(name).strip() if name else "")[:80] or "Caterer"}
