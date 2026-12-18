"""Group load curves, recurring peak windows and Peak Contribution Share (PCS)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from contracts.windows import slot_to_hhmm, window_slots


def group_curves(profiles: pd.DataFrame) -> pd.DataFrame:
    """b_group_curve: 'all' plus 'seg_<id>' per day_type x slot, from segment total_kw."""
    seg = profiles[["segment_id", "day_type", "slot", "total_kw"]].copy()
    seg["group"] = "seg_" + seg["segment_id"].astype(int).astype(str)
    seg = seg.rename(columns={"total_kw": "kw"}).drop(columns="segment_id")
    allc = (profiles.groupby(["day_type", "slot"], as_index=False)["total_kw"].sum(min_count=1)
            .rename(columns={"total_kw": "kw"}))
    allc["group"] = "all"
    out = pd.concat([allc, seg], ignore_index=True)[["group", "day_type", "slot", "kw"]]
    out["slot"] = out["slot"].astype("int64")
    return out.sort_values(["group", "day_type", "slot"]).reset_index(drop=True)


def find_peak_window(kw: np.ndarray, hours: float = 4, interval_minutes: int = 15) -> tuple[int, int]:
    """Start/end slot of the contiguous window (wrapping midnight) with the highest mean load."""
    spd = len(kw)
    width = int(hours * 60 // interval_minutes)
    k = np.nan_to_num(kw, nan=0.0)
    ext = np.r_[k, k[:width]]
    csum = np.r_[0, np.cumsum(ext)]
    means = (csum[width:width + spd] - csum[:spd]) / width
    start = int(means.argmax())
    return start, (start + width) % spd


def peak_windows(curves: pd.DataFrame, hours: float = 4, interval_minutes: int = 15) -> list[dict]:
    out = []
    for (grp, dt), c in curves.groupby(["group", "day_type"]):
        kw = c.sort_values("slot")["kw"].to_numpy(dtype=float)
        if np.all(np.isnan(kw)):
            continue
        st, en = find_peak_window(kw, hours, interval_minutes)
        avg = float(np.nanmean(kw))
        pk = float(np.nanmax(kw))
        out.append({"group": grp, "day_type": dt,
                    "peak_start": slot_to_hhmm(st, interval_minutes), "peak_end": slot_to_hhmm(en, interval_minutes),
                    "peak_kw": round(pk, 3), "avg_kw": round(avg, 3),
                    "par": round(pk / avg, 4) if avg > 0 else None})
    return out


def pcs(interval: pd.DataFrame, segments: pd.DataFrame, peak_window, interval_minutes: int = 15,
        split: str = "train") -> pd.DataFrame:
    """Share of peak-window energy by meter and by segment. A share of energy, not a causal claim."""
    iv = interval[(interval["split"] == split) & (interval["dq_flag"].isin(["ok", "register_mismatch"]))]
    slot = (iv["ts"].dt.hour * 60 + iv["ts"].dt.minute) // interval_minutes
    pk = iv[slot.isin(window_slots(peak_window, interval_minutes))]
    seg = segments[segments["window"] == split].set_index("meter_id")["segment_id"]
    m = pk.groupby("meter_id")["kwh"].sum()
    m = m[m.index.isin(seg.index)]
    total = m.sum()
    meter = pd.DataFrame({"level": "meter", "id": m.index.astype(str),
                          "segment_id": m.index.map(seg).astype("int64"),
                          "peak_kwh": m.values, "pcs_pct": 100 * m.values / total if total else np.nan})
    s = meter.groupby("segment_id")["peak_kwh"].sum()
    segdf = pd.DataFrame({"level": "segment", "id": "seg_" + s.index.astype(str),
                          "segment_id": s.index.astype("int64"), "peak_kwh": s.values,
                          "pcs_pct": 100 * s.values / total if total else np.nan})
    return pd.concat([segdf, meter], ignore_index=True)
