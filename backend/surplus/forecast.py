"""Muhurtham surge forecaster: tells NGOs which nights will bring wedding surplus, days ahead.

Dates come from a published panchang list (data/muhurtham.json, source and date inside). The size of the surge is
only shown once there is our own rescue history to compare against; until then the app says "no history yet"
instead of inventing a multiplier.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from .clock import now, parse

DATA = Path(__file__).resolve().parents[2] / "data" / "muhurtham.json"


def load(path: Path | None = None) -> dict:
    p = path or DATA
    if not p.exists():                                  # Lambda bundle keeps a copy next to the package
        p = Path(__file__).resolve().parent / "muhurtham.json"
    return json.loads(p.read_text(encoding="utf-8"))


def surge_ratio(rescues: list[dict], dates: set[str]) -> float | None:
    """Average posts on muhurtham nights / average on other nights, from our own history (None if too little)."""
    by_day: dict[str, int] = {}
    for r in rescues:
        d = parse(r["created_at"])
        d = (d - timedelta(hours=6)).date().isoformat()        # a 1 AM post belongs to the previous evening
        by_day[d] = by_day.get(d, 0) + 1
    m = [n for d, n in by_day.items() if d in dates]
    o = [n for d, n in by_day.items() if d not in dates]
    if len(m) < 3 or len(o) < 3:
        return None
    return round((sum(m) / len(m)) / max(sum(o) / len(o), 1e-9), 1)


def upcoming(rescues: list[dict] | None = None, days: int = 45, today: date | None = None) -> dict:
    cal = load()
    today = today or now().date()
    dates = set(cal["dates"])
    ahead = [d for d in sorted(dates) if today <= date.fromisoformat(d) <= today + timedelta(days=days)]
    ratio = surge_ratio(rescues or [], dates)
    nxt = ahead[0] if ahead else None
    if nxt:
        gap = (date.fromisoformat(nxt) - today).days
        headline = (f"Next wedding muhurtham: {date.fromisoformat(nxt).strftime('%a %d %b')} "
                    f"({'today' if gap == 0 else f'in {gap} days'}). Expect more late-night pickups.")
    else:
        headline = f"No wedding muhurtham in the next {days} days (kharmas or off-season). Fewer pickups expected."
    return {"headline": headline, "dates": ahead, "surge_ratio": ratio,
            "surge_note": (f"From our own history, muhurtham nights brought {ratio}x the usual posts."
                           if ratio else "No history yet to size the surge; dates only."),
            "source": cal["source"], "retrieved_at": cal["retrieved_at"], "note": cal["note"]}
