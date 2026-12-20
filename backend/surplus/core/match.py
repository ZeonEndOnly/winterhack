"""Match a posted surplus to recipients, then dispatch volunteers. All decisions here are plain code.

Ranking, in words:
1. A recipient is only considered if it is open when the food would arrive, has room tonight, accepts the
   food (veg/non-veg), and the food arrives at least 15 minutes before the dish's safety window closes.
2. Among those, the closest arrival wins. On a cold night, night shelters and street clusters get a
   25-minute head start in the ranking, because that is where hot food matters most.
3. A wedding's surplus can be split across several recipients; each dish is split by remaining capacity.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from ..services import geo
from .clock import hhmm, iso, now as _now, parse
from .rules import SAFETY_MARGIN_MIN, can_deliver

COLD_PRIORITY_TYPES = {"night_shelter", "street_cluster"}
COLD_BONUS_MIN = 25
MAX_DROPS = 4             # more stops than this is not practical for one night's volunteers
VEHICLE_SERVINGS = {"bicycle": 15, "bike": 30, "scooter": 30, "auto": 80, "car": 120, "van": 300}


def _open_at(rec: dict, t: datetime) -> bool:
    hours = rec.get("open", "24h")
    if hours == "24h":
        return True
    a, b = hours
    m = t.hour * 60 + t.minute
    ma = int(a[:2]) * 60 + int(a[3:])
    mb = int(b[:2]) * 60 + int(b[3:])
    return ma <= m < mb if ma < mb else (m >= ma or m < mb)


def _loc(x: dict) -> tuple[float, float]:
    return (float(x["lat"]), float(x["lon"]))


def nearest_volunteer_lead(venue: dict, volunteers: list[dict]) -> tuple[float, dict | None]:
    """Minutes for the closest available volunteer to reach the venue."""
    best, who = None, None
    for v in volunteers:
        if not v.get("available", True):
            continue
        t = geo.travel(_loc(v), _loc(venue))["minutes"]
        if best is None or t < best:
            best, who = t, v
    return (best if best is not None else 30.0), who


def rank_recipients(venue: dict, recipients: list[dict], lead_min: float, cold: bool,
                    at: datetime | None = None) -> list[dict]:
    at = parse(at) if at else _now()
    ranked = []
    for r in recipients:
        leg = geo.travel(_loc(venue), _loc(r))
        arrive = at + timedelta(minutes=lead_min + geo.HANDOVER_MIN + leg["minutes"])
        bonus = COLD_BONUS_MIN if (cold and r.get("type") in COLD_PRIORITY_TYPES) else 0
        ranked.append({"recipient": r, "leg": leg, "arrive_at": iso(arrive), "open": _open_at(r, arrive),
                       "rank_minutes": leg["minutes"] - bonus, "cold_priority": bool(bonus)})
    return sorted(ranked, key=lambda x: (not x["open"], x["rank_minutes"]))


def allocate(dishes: list[dict], ranked: list[dict], used: dict[str, int] | None = None) -> tuple[list[dict], list[dict]]:
    """Split routable dishes across ranked recipients. Returns (drops, unplaced dishes with reasons)."""
    used = dict(used or {})
    # Prefer places that can take a big share: fewer stops means fewer volunteers and less time on the road.
    total = sum(int(d["servings"]) for d in dishes if d.get("routable"))
    def small_penalty(c):          # up to +15 min for a place that can only take a small part of tonight's food
        room = int(c["recipient"].get("capacity", 0)) - used.get(c["recipient"]["id"], 0)
        return max(0.0, (min(total, 150) - room) / 10)
    ranked = sorted(ranked, key=lambda c: (not c["open"], c["rank_minutes"] + small_penalty(c)))
    drops: dict[str, dict] = {}
    unplaced = []
    for d in sorted((d for d in dishes if d.get("routable")), key=lambda d: d["window"]["closes_at"]):
        left = int(d["servings"])
        reasons = []
        for c in ranked:
            r = c["recipient"]
            if left <= 0:
                break
            rid = r["id"]
            if rid not in drops and len(drops) >= MAX_DROPS:
                reasons.append(f"already {MAX_DROPS} drop-off points for this post"); continue
            room = int(r.get("capacity", 0)) - used.get(rid, 0)
            if not c["open"]:
                reasons.append(f"{r['name']}: closed at arrival"); continue
            if room <= 0:
                reasons.append(f"{r['name']}: full tonight"); continue
            if not d.get("veg", True) and not r.get("accepts_nonveg", False):
                reasons.append(f"{r['name']}: veg only"); continue
            if not can_deliver(d["window"]["closes_at"], c["arrive_at"]):
                reasons.append(f"{r['name']}: would arrive after the safety window"); continue
            take = min(left, room)
            used[rid] = used.get(rid, 0) + take
            left -= take
            drop = drops.setdefault(rid, {"recipient_id": rid, "recipient": r["name"], "type": r.get("type"),
                                          "area": r.get("area"), "lat": r["lat"], "lon": r["lon"], "arrive_by": c["arrive_at"],
                                          "km": c["leg"]["km"], "drive_min": c["leg"]["minutes"],
                                          "route_source": c["leg"]["source"], "cold_priority": c["cold_priority"],
                                          "items": [], "servings": 0, "status": "planned"})
            drop["items"].append({"dish": d["name"], "servings": take, "veg": d.get("veg", True),
                                  "closes_at": d["window"]["closes_at"]})
            drop["servings"] += take
        if left > 0:
            unplaced.append({"dish": d["name"], "servings": left,
                             "reason": "; ".join(dict.fromkeys(reasons)) or "no recipient could take it in time"})
    for d in dishes:
        if not d.get("routable"):
            unplaced.append({"dish": d["name"], "servings": int(d["servings"]), "reason": d["window"]["reason"]})
    out = list(drops.values())
    for i, dr in enumerate(out, 1):
        dr["drop_id"] = f"D{i}"
        dr["why"] = why(dr)
    return out, unplaced


def why(drop: dict) -> str:
    """'Why this shelter?' in plain words, built from the numbers (the AI may reword it, never change it)."""
    first_close = min(i["closes_at"] for i in drop["items"])
    parts = [f"{drop['recipient']} is {drop['km']:.1f} km away (about {drop['drive_min']:.0f} min)",
             f"will take {drop['servings']} servings tonight",
             f"and the food arrives by {hhmm(parse(drop['arrive_by']))}, before the earliest dish window closes at "
             f"{hhmm(parse(first_close))}"]
    s = ", ".join(parts) + "."
    if drop.get("cold_priority"):
        s += " Cold night: shelters and street clusters are served first."
    return s


def dispatch(venue: dict, drops: list[dict], volunteers: list[dict], at: datetime | None = None) -> list[dict]:
    """Give each drop the nearest free volunteer whose vehicle can carry it and who gets there in time."""
    at = parse(at) if at else _now()
    busy: set[str] = set()
    # Most urgent drop first (earliest closing window), then the biggest.
    for dr in sorted(drops, key=lambda d: (min(i["closes_at"] for i in d["items"]), -d["servings"])):
        options, too_small = [], 0
        for v in volunteers:
            if not v.get("available", True) or v["id"] in busy:
                continue
            if VEHICLE_SERVINGS.get(v.get("vehicle", "bike"), 30) < dr["servings"]:
                too_small += 1
                continue
            to_venue = geo.travel(_loc(v), _loc(venue))["minutes"]
            arrive = at + timedelta(minutes=to_venue + geo.HANDOVER_MIN + dr["drive_min"])
            items_ok = all(can_deliver(i["closes_at"], arrive) for i in dr["items"])
            options.append((not items_ok, to_venue, v, arrive))
        options.sort(key=lambda o: (o[0], o[1]))
        if options and not options[0][0]:
            _, to_venue, v, arrive = options[0]
            busy.add(v["id"])
            dr.update(volunteer_id=v["id"], volunteer=v["name"], vehicle=v.get("vehicle"),
                      volunteer_eta_min=round(to_venue), arrive_by=iso(arrive), status="dispatched")
            dr["why"] = why(dr)
        else:
            why_not = (f"No free volunteer has a vehicle big enough for {dr['servings']} servings"
                       if too_small and not options else
                       f"No free volunteer can deliver it {SAFETY_MARGIN_MIN} min before the window closes")
            dr.update(volunteer_id=None, volunteer=None, status="needs_volunteer",
                      note=why_not + ". The recipient can collect it themselves.")
    return drops
