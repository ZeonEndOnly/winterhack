"""Statistical anomaly screening, joined to meter events by meter and date.

Every flag is a screen for human review: status is always "requires review".
Nothing here is called theft or a fault.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from contracts.windows import window_slots

STATUS = "requires review"


def _daily(interval: pd.DataFrame) -> pd.DataFrame:
    iv = interval.copy()
    iv["date"] = iv["ts"].dt.normalize()
    good = iv["dq_flag"].isin(["ok", "register_mismatch"])
    d = iv[good].groupby(["meter_id", "date"])["kwh"].sum(min_count=1).rename("kwh").reset_index()
    return d.sort_values(["meter_id", "date"])


def sudden_changes(daily: pd.DataFrame, up: float = 1.0, down: float = 0.6, min_base_kwh: float = 0.5) -> pd.DataFrame:
    d = daily.copy()
    d["base"] = d.groupby("meter_id")["kwh"].transform(lambda s: s.shift(1).rolling(7, min_periods=4).median())
    d = d[d["base"] > min_base_kwh]
    d["chg"] = (d["kwh"] - d["base"]) / d["base"]
    inc = d[d["chg"] >= up].assign(flag_type="sudden_increase")
    dec = d[d["chg"] <= -down].assign(flag_type="sudden_decrease")
    out = pd.concat([inc, dec])
    # keep the first day of each run per meter/flag
    out = out.sort_values("date").groupby(["meter_id", "flag_type"]).head(1)
    out["score"] = np.clip(out["chg"].abs() / 2, 0, 1)
    out["evidence"] = out.apply(lambda r: f"Daily kWh {r.kwh:.1f} vs prior 7-day median {r.base:.1f} ({r.chg:+.0%})", axis=1)
    return out[["meter_id", "date", "flag_type", "score", "evidence"]]


def sustained_night_load(interval: pd.DataFrame, night_window, interval_minutes: int = 15,
                         ratio: float = 2.0, min_nights: int = 3) -> pd.DataFrame:
    iv = interval[interval["dq_flag"].isin(["ok", "register_mismatch"])]
    slot = (iv["ts"].dt.hour * 60 + iv["ts"].dt.minute) // interval_minutes
    n = iv[slot.isin(window_slots(night_window, interval_minutes))].copy()
    n["date"] = n["ts"].dt.normalize()
    base = n[n["split"] == "train"].groupby("meter_id")["avg_kw"].mean()
    nightly = n[n["split"] != "train"].groupby(["meter_id", "date"])["avg_kw"].mean().reset_index()
    nightly["base"] = nightly["meter_id"].map(base)
    nightly = nightly[nightly["base"] > 0]
    nightly["r"] = nightly["avg_kw"] / nightly["base"]
    hi = nightly[nightly["r"] >= ratio]
    rows = []
    for m, g in hi.groupby("meter_id"):
        if len(g) >= min_nights:
            rows.append({"meter_id": m, "date": g["date"].min(), "flag_type": "sustained_night_load",
                         "score": float(min(1, g["r"].median() / 4)),
                         "evidence": f"Night mean load {g['r'].median():.1f}x its train baseline on {len(g)} nights"})
    return pd.DataFrame(rows, columns=["meter_id", "date", "flag_type", "score", "evidence"])


def missing_blocks(interval: pd.DataFrame, min_run: int = 4) -> pd.DataFrame:
    iv = interval.sort_values(["meter_id", "ts"])
    miss = (iv["dq_flag"] == "missing").to_numpy()
    mid = iv["meter_id"].to_numpy()
    rows, run, start = [], 0, None
    for i in range(len(iv)):
        if miss[i] and (run == 0 or mid[i] == mid[i - 1]):
            if run == 0:
                start = i
            run += 1
        else:
            if run >= min_run:
                rows.append((start, run))
            run, start = (1, i) if miss[i] else (0, None)
    if run >= min_run:
        rows.append((start, run))
    out = [{"meter_id": iv["meter_id"].iat[s], "date": iv["ts"].iat[s].normalize(), "flag_type": "missing_block",
            "score": float(min(1, r / 16)), "evidence": f"{r} consecutive intervals missing"} for s, r in rows]
    return pd.DataFrame(out, columns=["meter_id", "date", "flag_type", "score", "evidence"])


def register_inconsistency(interval: pd.DataFrame, min_count: int = 1) -> pd.DataFrame:
    rm = interval[interval["dq_flag"] == "register_mismatch"].copy()
    rm["date"] = rm["ts"].dt.normalize()
    g = rm.groupby(["meter_id", "date"]).size().reset_index(name="n")
    g = g[g["n"] >= min_count]
    g["flag_type"] = "register_inconsistency"
    g["score"] = np.clip(g["n"] / 8, 0.2, 1)
    g["evidence"] = g["n"].map(lambda n: f"{n} interval(s) disagree with register difference")
    return g[["meter_id", "date", "flag_type", "score", "evidence"]]


def unusual_profile(interval: pd.DataFrame, segments: pd.DataFrame, profiles: pd.DataFrame,
                    interval_minutes: int = 15, z: float = 6.0) -> pd.DataFrame:
    iv = interval[interval["dq_flag"] == "ok"].copy()
    iv["date"] = iv["ts"].dt.normalize()
    iv["slot"] = (iv["ts"].dt.hour * 60 + iv["ts"].dt.minute) // interval_minutes
    seg = segments.sort_values("window").drop_duplicates("meter_id", keep="last").set_index("meter_id")["segment_id"]
    wide = iv.pivot_table(index=["meter_id", "date"], columns="slot", values="avg_kw")
    wide = wide.dropna(thresh=int(wide.shape[1] * 0.9))
    if wide.empty:
        return pd.DataFrame(columns=["meter_id", "date", "flag_type", "score", "evidence"])
    shape = wide.div(wide.sum(axis=1), axis=0).fillna(0)
    ref = (profiles[profiles["day_type"] == "weekday"].pivot_table(index="segment_id", columns="slot", values="mean_kw"))
    ref = ref.div(ref.sum(axis=1), axis=0).reindex(columns=shape.columns).fillna(0)
    sid = shape.index.get_level_values("meter_id").map(seg)
    ok = ~pd.isna(sid)
    shape, sid = shape[ok], sid[ok].astype(int)
    dist = np.sqrt(((shape.to_numpy() - ref.reindex(sid).to_numpy()) ** 2).sum(axis=1))
    d = pd.Series(dist, index=shape.index)
    zz = (d - d.median()) / (1.4826 * (d - d.median()).abs().median() + 1e-12)
    hit = zz[zz >= z].reset_index(name="z")
    hit = hit.sort_values("z", ascending=False).groupby("meter_id").head(1)
    hit["flag_type"] = "unusual_profile"
    hit["score"] = np.clip(hit["z"] / 10, 0, 1)
    hit["evidence"] = hit["z"].map(lambda v: f"Daily shape far from its segment's typical shape (robust z={v:.1f})")
    return hit[["meter_id", "date", "flag_type", "score", "evidence"]]


def attach_events(flags: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    f = flags.copy()
    f["date"] = pd.to_datetime(f["date"]).dt.normalize()
    if events is None or events.empty:
        f["related_events"] = 0
    else:
        ev = events.assign(date=pd.to_datetime(events["event_start"]).dt.normalize())
        c = ev.groupby(["meter_id", "date"]).size().rename("related_events")
        f = f.join(c, on=["meter_id", "date"])
        f["related_events"] = f["related_events"].fillna(0)
        f["evidence"] = [e if n <= 0 else f"{e}; {int(n)} meter event(s) the same day"
                         for e, n in zip(f["evidence"].astype(str), f["related_events"])]
    f["related_events"] = f["related_events"].astype("int64")
    f["date"] = f["date"].dt.date
    f["status"] = STATUS
    return f


def detect(interval, segments, profiles, events, night_window, interval_minutes: int = 15) -> pd.DataFrame:
    daily = _daily(interval)
    parts = [sudden_changes(daily), sustained_night_load(interval, night_window, interval_minutes),
             missing_blocks(interval), register_inconsistency(interval),
             unusual_profile(interval, segments, profiles, interval_minutes)]
    parts = [p for p in parts if not p.empty]
    if not parts:
        flags = pd.DataFrame(columns=["meter_id", "date", "flag_type", "score", "evidence"])
    else:
        flags = pd.concat(parts, ignore_index=True)
    flags["meter_id"] = flags["meter_id"].astype(str)
    flags["score"] = flags["score"].astype(float)
    out = attach_events(flags, events)
    return out.sort_values("score", ascending=False).reset_index(drop=True)[
        ["meter_id", "date", "flag_type", "score", "evidence", "related_events", "status"]]
