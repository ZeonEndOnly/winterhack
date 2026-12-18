"""Peak Relief Potential Score (PRPS) per segment, with documented, tunable weights."""
from __future__ import annotations

import pandas as pd

DEFAULT_WEIGHTS = {
    "w_peak_share": 0.35,
    "w_peakiness": 0.20,
    "w_shift_opportunity": 0.25,
    "w_stability": 0.10,
    "w_data_confidence": 0.10,
    "notes": (
        "Each part is min-max normalised across segments (0 = lowest, 1 = highest). "
        "peak_share = segment's PCS; peakiness = median PAR; shift_opportunity = peak-window kWh x "
        "headroom in off-peak destination; stability = 1 - median CV; data_confidence = mean coverage x "
        "mean assignment confidence. Weights sum to 1."
    ),
}
PARTS = ["peak_share", "peakiness", "shift_opportunity", "stability", "data_confidence"]


def _norm(s: pd.Series) -> pd.Series:
    lo, hi = s.min(), s.max()
    if pd.isna(lo) or hi == lo:
        return s * 0 + 0.5
    return (s - lo) / (hi - lo)


def prps(features: pd.DataFrame, segments: pd.DataFrame, pcs_df: pd.DataFrame, curves: pd.DataFrame,
         dest_slots, weights: dict | None = None, window: str = "train") -> pd.DataFrame:
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    f = features[features["window"] == window].merge(
        segments[segments["window"] == window][["meter_id", "segment_id", "segment_label", "assign_confidence"]],
        on="meter_id")
    g = f.groupby(["segment_id", "segment_label"]).agg(
        par=("par", "median"), cv=("cv", "median"), coverage=("coverage", "mean"),
        conf=("assign_confidence", "mean")).reset_index()
    seg_pcs = pcs_df[pcs_df["level"] == "segment"].set_index("segment_id")["pcs_pct"]
    g["peak_share"] = g["segment_id"].map(seg_pcs).fillna(0) / 100
    seg_peak_kwh = pcs_df[pcs_df["level"] == "segment"].set_index("segment_id")["peak_kwh"]
    # headroom: how empty the group's own destination window is vs its own peak
    wk = curves[curves["day_type"] == "weekday"]
    head = {}
    for sid in g["segment_id"]:
        c = wk[wk["group"] == f"seg_{sid}"].set_index("slot")["kw"]
        head[sid] = float(1 - c.reindex(dest_slots).mean() / c.max()) if len(c) and c.max() > 0 else 0.0
    g["shift_opportunity"] = g["segment_id"].map(seg_peak_kwh).fillna(0) * g["segment_id"].map(head)
    g["peakiness"] = g["par"]
    g["stability"] = 1 - g["cv"]
    g["data_confidence"] = g["coverage"] * g["conf"]
    out = g[["segment_id", "segment_label"]].copy()
    for p in PARTS:
        out[f"{p}_n"] = _norm(g[p]).astype(float)
    out["prps"] = sum(w[f"w_{p}"] * out[f"{p}_n"] for p in PARTS)
    out["rank"] = out["prps"].rank(ascending=False, method="first").astype("int64")
    out["segment_id"] = out["segment_id"].astype("int64")
    return out.sort_values("rank").reset_index(drop=True)
