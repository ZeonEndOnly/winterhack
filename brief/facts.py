"""Build the facts for the evening brief. Code decides every number here; the AI only words them.

`build_facts` uses pandas and runs offline (pipeline / dashboard). Its output is a plain JSON-able
dict, which is what the Lambda and the Bedrock writer receive.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAX_AGE_DAYS_DEFAULT = 7
IST = timezone(timedelta(hours=5, minutes=30))
REVIEW_MIN_SCORE = 0.6
DATA_GAP_FLAGS = {"missing_block"}     # gaps in the readings are a data problem, not a reason to visit a consumer


def meters_to_review(an) -> int:
    """One rule for the brief and the dashboard tile: behaviour flags with score >= 0.6."""
    if an is None or not len(an):
        return 0
    a = an[(an["score"] >= REVIEW_MIN_SCORE) & (~an["flag_type"].isin(DATA_GAP_FLAGS))]
    return int(a["meter_id"].nunique())


def as_ist(dt: datetime) -> datetime:
    """Timestamps without a zone are taken as IST (the project's clock); zoned ones are converted."""
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt.astimezone(IST)


def built_age(built_at: str, now: datetime | None = None) -> timedelta:
    """How long ago the artifacts were built, safe across machines in different time zones."""
    age = as_ist(now or datetime.now(IST)) - as_ist(datetime.fromisoformat(built_at))
    return max(age, timedelta(0))


def build_facts(art: Path) -> dict:
    import pandas as pd

    art = Path(art)
    rj = lambda n: json.loads((art / n).read_text(encoding="utf-8")) if (art / n).exists() else None  # noqa: E731
    rp = lambda n: pd.read_parquet(art / n) if (art / n).exists() else None  # noqa: E731
    man, dq, summ, pw, recs = (rj(n) for n in ("manifest.json", "a_data_quality.json", "a_segment_summary.json",
                                                 "b_peak_windows.json", "b_recommendations.json"))
    pcs, sens, an = rp("b_pcs.parquet"), rp("b_sensitivity.parquet"), rp("b_anomalies.parquet")
    if not (man and summ and pw and pcs is not None and sens is not None):
        raise FileNotFoundError("artifacts incomplete: need manifest, segment summary, peak windows, pcs, sensitivity")

    seg = pcs[pcs["level"] == "segment"].sort_values("pcs_pct", ascending=False).iloc[0]
    sid = int(seg["segment_id"])
    s = next(x for x in summ if x["segment_id"] == sid)
    total_meters = sum(x["n_meters"] for x in summ)
    sysw = next(p for p in pw if p["group"] == "all" and p["day_type"] == "weekday")
    s10 = sens[(sens["segment_id"] == sid) & (sens["shift_pct"] == 10)].iloc[0]
    rec = next((r for r in (recs or []) if r["target_segment_id"] == sid), (recs or [None])[0])
    flagged = meters_to_review(an)
    gaps = int(an[an["flag_type"].isin(DATA_GAP_FLAGS)]["meter_id"].nunique()) if an is not None and len(an) else 0
    return {
        "segment_label": s["segment_label"],
        "segment_meters": int(s["n_meters"]),
        "segment_share_of_base_pct": round(100 * s["n_meters"] / total_meters, 0) if total_meters else None,
        "segment_peak_share_pct": round(float(seg["pcs_pct"]), 0),
        "system_peak_start": sysw["peak_start"],
        "system_peak_end": sysw["peak_end"],
        "system_peak_kw": round(float(sysw["peak_kw"]), 0),
        "shift_pct": 10,
        "dest_start": (man.get("dest_window") or ["10:00", "16:00"])[0],
        "dest_end": (man.get("dest_window") or ["10:00", "16:00"])[1],
        "peak_cut_kw": round(float(s10["peak_reduction_kw"]), 1),
        "peak_cut_pct": round(float(s10["peak_reduction_pct"]), 1),
        "energy_moved_kwh": round(float(s10["energy_shifted_kwh"]), 0),
        "action": rec["action"] if rec else None,
        "confidence": rec["confidence"] if rec else "low",
        "meters_to_review": int(flagged),
        "meters_with_data_gaps": gaps,
        "total_meters": int(dq["meters"]) if dq else int(total_meters),
        "data_from": dq["date_range"][0][:10] if dq else None,
        "data_to": dq["date_range"][1][:10] if dq else None,
        "producer": man.get("producer"),
        "built_at": man.get("created_at"),
    }


def freshness(facts: dict, now: datetime | None = None, max_age_days: int = MAX_AGE_DAYS_DEFAULT) -> dict:
    """How old the artifacts are, and whether they are too old to advise on."""
    try:
        age = built_age(facts["built_at"], now).total_seconds() / 86400
    except Exception:  # noqa: BLE001
        return {"age_days": None, "stale": True, "reason": "build time unknown"}
    stale = age > max_age_days
    return {"age_days": round(age, 1), "stale": stale,
            "reason": f"data built {age:.1f} days ago (limit {max_age_days})" if stale else None}
