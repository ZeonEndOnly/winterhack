"""Rule-based recommendation engine: evidence -> action, each with target, effect, confidence, assumptions.

Rules (evaluated per segment, in PRPS rank order):
  R-SHIFT   high peak contribution and peaky shape   -> time-of-day incentive to shift to off-peak
  R-NIGHT   night-dominant load                       -> no peak action; keep night off-peak
  R-BASE    flat, high always-on load                 -> efficiency audit (reduce, not shift)
  R-LOW     small peak contribution                   -> no targeted action
  R-REVIEW  high-score anomaly flags                  -> field review (requires review, not a finding)
"""
from __future__ import annotations

import pandas as pd

SHIFT_PCT_FOR_ESTIMATE = 10.0


def _confidence(cov: float, conf: float, n: int) -> str:
    if cov >= 0.95 and conf >= 0.8 and n >= 30:
        return "high"
    if cov >= 0.8 and conf >= 0.6 and n >= 10:
        return "medium"
    return "low"


def build(prps: pd.DataFrame, pcs_df: pd.DataFrame, features: pd.DataFrame, segments: pd.DataFrame,
          sensitivity: pd.DataFrame, anomalies: pd.DataFrame, meta: pd.DataFrame, dest_window,
          window: str = "train") -> list[dict]:
    f = features[features["window"] == window].merge(
        segments[segments["window"] == window][["meter_id", "segment_id", "assign_confidence"]], on="meter_id")
    seg = f.groupby("segment_id").agg(
        n=("meter_id", "nunique"), par=("par", "median"), night=("night_ratio", "median"),
        lf=("load_factor", "median"), avg_kw=("avg_kw", "median"), cov=("coverage", "mean"),
        conf=("assign_confidence", "mean"))
    seg_pcs = pcs_df[pcs_df["level"] == "segment"].set_index("segment_id")["pcs_pct"]
    overall_avg = f["avg_kw"].median()
    n_meters = meta["meter_id"].nunique() if meta is not None and len(meta) else f["meter_id"].nunique()
    n_det = int(meta["has_details"].sum()) if meta is not None and len(meta) else 0
    dq_base = f"{n_det}/{n_meters} meters have consumer details"

    recs: list[dict] = []
    for _, r in prps.sort_values("rank").iterrows():
        sid = int(r["segment_id"])
        if sid not in seg.index:
            continue
        s = seg.loc[sid]
        p = float(seg_pcs.get(sid, 0.0))
        conf = _confidence(s["cov"], s["conf"], s["n"])
        dq = f"{dq_base}; segment coverage {s['cov']:.0%}, assignment confidence {s['conf']:.0%}"
        sens = sensitivity[(sensitivity["segment_id"] == sid) & (sensitivity["shift_pct"] == SHIFT_PCT_FOR_ESTIMATE)]
        evidence = [f"Contributes {p:.1f}% of peak-window energy", f"PRPS {r['prps']:.2f} (rank {int(r['rank'])})",
                    f"Median peak-to-average ratio {s['par']:.2f}"]
        if p >= 25 and s["par"] >= 2.0:
            eff = sens.iloc[0] if len(sens) else None
            recs.append(dict(
                action=f"Offer a time-of-day incentive to move peak-hour appliance use to {dest_window[0]}-{dest_window[1]}.",
                evidence=evidence,
                estimated_effect={"peak_kw": round(float(eff["peak_reduction_kw"]), 2) if eff is not None else None,
                                  "shifted_kwh": round(float(eff["energy_shifted_kwh"]), 2) if eff is not None else None,
                                  "inr_or_null": None},
                confidence=conf,
                assumptions=[f"{SHIFT_PCT_FOR_ESTIMATE:.0f}% of the segment's peak-window energy shifts",
                             "Full participation; shifted use spreads evenly", "No tariff data used, so no INR estimate"],
                sid=sid, label=r["segment_label"], dq=dq))
        elif s["night"] >= 1.3:
            recs.append(dict(
                action="No peak action. Keep night load off-peak and monitor its trend.",
                evidence=evidence + [f"Night load {s['night']:.1f}x its daily average"],
                estimated_effect={"peak_kw": 0.0, "shifted_kwh": 0.0, "inr_or_null": None}, confidence=conf,
                assumptions=["Night window stays off-peak for the network"], sid=sid, label=r["segment_label"], dq=dq))
        elif s["lf"] >= 0.55 and s["avg_kw"] >= overall_avg:
            recs.append(dict(
                action="Run an energy-efficiency check for always-on equipment (reduce, rather than shift).",
                evidence=evidence + [f"Load factor {s['lf']:.2f}: flat, high base load"],
                estimated_effect={"peak_kw": None, "shifted_kwh": None, "inr_or_null": None}, confidence="low",
                assumptions=["Base load is reducible, not shiftable; effect not estimated"],
                sid=sid, label=r["segment_label"], dq=dq))
        else:
            eff = sens.iloc[0] if len(sens) else None
            recs.append(dict(
                action="No targeted action; include in general awareness messaging.",
                evidence=evidence,
                estimated_effect={"peak_kw": round(float(eff["peak_reduction_kw"]), 2) if eff is not None else None,
                                  "shifted_kwh": round(float(eff["energy_shifted_kwh"]), 2) if eff is not None else None,
                                  "inr_or_null": None},
                confidence=conf, assumptions=["Small peak share limits the benefit of a targeted programme"],
                sid=sid, label=r["segment_label"], dq=dq))

    if anomalies is not None and len(anomalies):
        hi = anomalies[anomalies["score"] >= 0.6]
        if len(hi):
            top_seg = segments.drop_duplicates("meter_id").set_index("meter_id")["segment_id"]
            sids = hi["meter_id"].map(top_seg).dropna()
            recs.append(dict(
                action="Send flagged meters for field review. These are statistical screens, not findings.",
                evidence=[f"{hi['meter_id'].nunique()} meters with high-score flags",
                          "Flag types: " + ", ".join(sorted(hi["flag_type"].unique())),
                          f"{int((hi['related_events'] > 0).sum())} flags coincide with meter events"],
                estimated_effect={"peak_kw": None, "shifted_kwh": None, "inr_or_null": None}, confidence="medium",
                assumptions=["Flags need a human check before any action"],
                sid=int(sids.mode().iat[0]) if len(sids) else -1, label="Flagged meters", dq=dq_base))

    out = []
    for i, r in enumerate(recs, 1):
        out.append({"rec_id": f"R{i}", "priority": i, "target_segment_id": int(r["sid"]),
                    "target_label": str(r["label"]), "evidence": r["evidence"], "action": r["action"],
                    "estimated_effect": r["estimated_effect"], "confidence": r["confidence"],
                    "assumptions": r["assumptions"], "data_quality_note": r["dq"]})
    return out
