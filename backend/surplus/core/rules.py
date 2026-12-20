"""Food-safety triage. Deterministic rules only: the AI never decides whether food is safe to route.

Rule (conservative, to be confirmed with the NGO partner before it is claimed in public):
* Cooked food is safe for a limited time once it is out of hot holding. The clock starts when the dish left the
  heat (or when it was cooked, if it was never kept hot).
* High-risk dishes (rice, dairy, meat, egg, fish, gravies with curd) get 2 hours. Medium-risk (dal, sabzi,
  curries without dairy) get 2 hours. Low-risk dry items (roti, puri, veg fried snacks, sweets without milk) get 4 hours.
  Milk sweets (gulab jamun, barfi, peda) count as high risk.
* A pickup is only planned if the food can reach the recipient with a safety margin before the window closes.
* Once a window has closed, routing is blocked. Nothing overrides this, including the caterer or the AI.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from .clock import iso, now as _now, parse

WINDOW_HOURS = {"high": 2.0, "medium": 2.0, "low": 4.0}
SAFETY_MARGIN_MIN = 15          # food must arrive at least this long before its window closes
MIN_USEFUL_MIN = 20             # below this, there is no realistic time to pick up and deliver

# Keyword lists, checked in order high -> medium -> low. Unknown dishes default to high (fail safe).
_HIGH = ["rice", "biryani", "biriyani", "pulao", "pulav", "khichdi", "pongal", "curd", "dahi", "raita", "paneer",
         "kheer", "payasam", "pudding", "double ka meetha", "shahi tukda", "halwa", "rabdi", "rasmalai", "basundi", "milk", "cream", "malai", "makhani", "khoya", "kulfi",
         "egg", "chicken", "mutton", "lamb", "goat", "beef", "pork", "ham", "sausage", "fish", "prawn", "shrimp",
         "crab", "meat", "keema", "kebab", "kabab", "tikka", "korma", "butter masala", "gulab jamun", "barfi", "burfi",
         "peda", "kalakand", "rasgulla", "rasagulla", "sandesh", "cham cham", "milk cake", "kova", "khova",
         "kadhi", "custard", "ice cream", "shrikhand", "lemon rice", "curd rice", "bisi bele", "fried rice", "noodles",
         "manchurian", "salad", "chutney", "pachadi"]
_MEDIUM = ["dal", "daal", "sambar", "sambhar", "rasam", "curry", "sabzi", "sabji", "subzi", "chole", "chana",
           "rajma", "aloo", "gobi", "bhindi", "kofta", "gravy", "kootu", "poriyal", "avial", "veg", "pav bhaji",
           "upma", "idli", "dosa", "vada sambar"]
_LOW = ["roti", "chapati", "naan", "kulcha", "paratha", "puri", "poori", "bhatura", "papad", "pakora", "samosa",
        "vada", "bonda", "mixture", "namkeen", "laddu", "laddoo", "mysore pak", "jalebi",
        "boondi", "chikki", "bread", "bun", "cookies", "biscuit", "murukku", "chakli"]
# Words that mean the dish is not vegetarian, whatever the form says (fail safe for veg-only places).
NONVEG = ["egg", "chicken", "mutton", "lamb", "goat", "beef", "pork", "ham", "sausage", "fish", "prawn", "shrimp",
          "crab", "meat", "keema", "kheema", "non veg", "nonveg", "non-veg",
          "seekh", "kabab", "kebab", "anda", "murgh", "gosht", "haleem"]


def looks_nonveg(dish_name: str) -> bool:
    n = re.sub(r"[^a-z ]", " ", dish_name.lower())
    return any(re.search(rf"\b{re.escape(w.replace('-', ' '))}s?\b", n) for w in NONVEG)


def risk_class(dish_name: str) -> str:
    """Highest risk wins (fail safe): 'aloo paratha' is medium because of the potato filling."""
    n = re.sub(r"[^a-z ]", " ", dish_name.lower())
    for cls, words in (("high", _HIGH), ("medium", _MEDIUM), ("low", _LOW)):
        if any(re.search(rf"\b{re.escape(w)}", n) for w in words):
            return cls
    return "high"


@dataclass
class Window:
    risk: str
    clock_start: str
    closes_at: str
    minutes_left: int
    status: str            # "open" | "closing" | "closed"
    reason: str


def window(dish: dict, at: datetime | None = None) -> Window:
    """Rescue window for one dish. `dish` needs name, cooked_at, and optionally kept_hot + off_heat_at."""
    at = parse(at) if at else _now()
    risk = dish.get("risk") or risk_class(dish["name"])
    kept_hot = bool(dish.get("kept_hot"))
    start = parse(dish.get("off_heat_at") or dish["cooked_at"]) if kept_hot else parse(dish["cooked_at"])
    closes = start + timedelta(hours=WINDOW_HOURS[risk])
    left = int((closes - at).total_seconds() // 60)
    if left <= 0:
        status, reason = "closed", "Safety window has closed. This dish cannot be routed to people."
    elif left < MIN_USEFUL_MIN + SAFETY_MARGIN_MIN:
        status, reason = "closing", f"Only {left} min left, not enough time to deliver safely."
    else:
        source = "leaving the heat" if kept_hot else "cooking"
        status, reason = "open", f"{left} min left ({risk} risk, {WINDOW_HOURS[risk]:g} h from {source})."
    return Window(risk, iso(start), iso(closes), max(left, 0), status, reason)


def can_deliver(closes_at: str, arrive_at: datetime) -> bool:
    """Hard rule used by matching: arrival must be SAFETY_MARGIN_MIN before the window closes."""
    return parse(arrive_at) <= parse(closes_at) - timedelta(minutes=SAFETY_MARGIN_MIN)


def triage(dishes: list[dict], at: datetime | None = None) -> list[dict]:
    """Attach risk class and window to each dish. Closed or closing dishes are marked not routable."""
    out = []
    for d in dishes:
        w = window(d, at)
        out.append({**d, "risk": w.risk, "window": w.__dict__, "routable": w.status == "open"})
    return out
