"""Energy-fingerprint features per meter per window (each calendar month, plus each split)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from contracts.windows import window_slots

USABLE = ["ok", "register_mismatch"]
FEATURE_ORDER = ["avg_kw", "peak_kw", "par", "load_factor", "peak_share", "night_ratio", "evening_share", "cv",
                 "weekend_diff", "voltage_iqr", "current_iqr", "thd_median", "temp_median", "event_rate"]


def _features(sub: pd.DataFrame, events: pd.DataFrame | None, cfg: dict, iv: int) -> pd.DataFrame:
    spd = 24 * 60 // iv
    w = cfg["windows"]
    peak, eve, night = (window_slots(w[k], iv) for k in ("peak", "evening", "night"))
    n_days = sub["ts"].dt.normalize().nunique()
    ok = sub[sub["dq_flag"].isin(USABLE)].copy()
    ok["slot"] = (ok["ts"].dt.hour * 60 + ok["ts"].dt.minute) // iv
    ok["weekend"] = ok["ts"].dt.dayofweek >= 5
    g = ok.groupby("meter_id")
    tot = g["kwh"].sum()
    q = lambda c, p: g[c].quantile(p)  # noqa: E731
    f = pd.DataFrame({"avg_kw": g["avg_kw"].mean(), "peak_kw": q("avg_kw", 0.99)})
    f["par"] = f["peak_kw"] / f["avg_kw"]
    f["load_factor"] = f["avg_kw"] / f["peak_kw"]
    f["peak_share"] = ok[ok["slot"].isin(peak)].groupby("meter_id")["kwh"].sum() / tot
    f["evening_share"] = ok[ok["slot"].isin(eve)].groupby("meter_id")["kwh"].sum() / tot
    f["night_ratio"] = ok[ok["slot"].isin(night)].groupby("meter_id")["avg_kw"].mean() / f["avg_kw"]
    f["cv"] = g["avg_kw"].std() / f["avg_kw"]
    wk = ok.groupby(["meter_id", "weekend"])["avg_kw"].mean().unstack()
    f["weekend_diff"] = ((wk.get(True) - wk.get(False)) / wk.get(False)) if {True, False} <= set(wk.columns) else np.nan
    for c, name in (("voltage", "voltage_iqr"), ("current", "current_iqr")):
        f[name] = q(c, 0.75) - q(c, 0.25)
    f["thd_median"] = g["thd"].median()
    f["temp_median"] = g["temperature"].median()
    if events is not None and len(events):
        a, b = sub["ts"].min(), sub["ts"].max()
        e = events[(events["event_start"] >= a) & (events["event_start"] <= b)].groupby("meter_id").size()
        f["event_rate"] = e.reindex(f.index).fillna(0) / max(n_days, 1)
    else:
        f["event_rate"] = np.nan
    expected = sub.groupby("meter_id").size()          # grid rows in the window for each meter
    f["coverage"] = (g.size() / expected.reindex(f.index)).clip(0, 1)
    valid_day = ok.groupby(["meter_id", ok["ts"].dt.normalize()]).size()
    f["n_valid_days"] = (valid_day[valid_day >= 0.9 * spd].groupby(level=0).size()
                         .reindex(f.index).fillna(0).astype("int64"))
    f = f.replace([np.inf, -np.inf], np.nan)
    return f.reset_index()


def build(interval: pd.DataFrame, events: pd.DataFrame | None, cfg: dict, iv: int) -> pd.DataFrame:
    parts = []
    for split in ("train", "val"):
        sub = interval[interval["split"] == split]
        if len(sub):
            parts.append(_features(sub, events, cfg, iv).assign(window=split))
    for month, sub in interval.groupby(interval["ts"].dt.strftime("%Y-%m")):
        parts.append(_features(sub, events, cfg, iv).assign(window=month))
    out = pd.concat(parts, ignore_index=True)
    cols = ["meter_id", "window"] + FEATURE_ORDER + ["coverage", "n_valid_days"]
    out = out[cols]
    for c in FEATURE_ORDER + ["coverage"]:
        out[c] = out[c].astype(float)
    return out
