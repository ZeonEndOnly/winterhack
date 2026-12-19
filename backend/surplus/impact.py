"""Running totals, counted only from delivered drops (never from planned ones)."""
from __future__ import annotations

KG_PER_SERVING = 0.25        # assumption: one adult plate serving is about 250 g (shown next to the number)


def totals(rescues: list[dict]) -> dict:
    meals, places, posts, rescued_posts = 0, set(), 0, 0
    for r in rescues:
        posts += 1
        served = 0
        for dr in r.get("drops", []):
            if dr.get("delivered"):
                served += int(dr["delivered"].get("served", 0))
                places.add(dr["recipient_id"])
        meals += served
        rescued_posts += 1 if served else 0
    return {"meals_served": meals, "kg_diverted": round(meals * KG_PER_SERVING, 1),
            "kg_note": f"estimate at {int(KG_PER_SERVING * 1000)} g per serving",
            "posts": posts, "posts_rescued": rescued_posts, "recipients_reached": len(places)}
