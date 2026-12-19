"""Module B: artifacts/a_* -> artifacts/b_*.

Usage: python module_b/run_b.py [--artifacts artifacts/] [--split train]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from contracts.schemas import load_config  # noqa: E402
from contracts.windows import pick_destination, window_slots  # noqa: E402
from module_b import anomaly_detection, peak_intelligence, recommendations, scoring  # noqa: E402
from module_b.simulator import simulate  # noqa: E402


def sensitivity(curves: pd.DataFrame, peak_window, dest_window, iv: int) -> pd.DataFrame:
    """Shift 5/10/15% of each segment's peak-window energy; measure effect on the 'all' weekday peak."""
    allc = curves[(curves["group"] == "all") & (curves["day_type"] == "weekday")]
    rows = []
    for grp in sorted(g for g in curves["group"].unique() if g.startswith("seg_")):
        seg = curves[(curves["group"] == grp) & (curves["day_type"] == "weekday")]
        for pct in (5.0, 10.0, 15.0):
            r = simulate(seg[["slot", "kw"]], tuple(peak_window), tuple(dest_window), pct, 1.0, iv)
            delta = r.scenario.set_index("slot")["kw"] - r.baseline.set_index("slot")["kw"]
            base = allc.set_index("slot")["kw"].reindex(delta.index).fillna(0)
            new = base + delta
            red = float(base.max() - new.max())
            rows.append({"segment_id": int(grp[4:]), "shift_pct": pct, "peak_reduction_kw": red,
                         "peak_reduction_pct": 100 * red / base.max() if base.max() else 0.0,
                         "energy_shifted_kwh": r.energy_shifted_kwh})
    return pd.DataFrame(rows).astype({"segment_id": "int64"})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifacts", default=str(ROOT / "artifacts"))
    ap.add_argument("--split", default="train")
    a = ap.parse_args()
    art = Path(a.artifacts)
    cfg = load_config()
    iv = cfg["interval_minutes"]
    peak_w, night_w = cfg["windows"]["peak"], cfg["windows"]["night"]

    interval = pd.read_parquet(art / "a_interval_clean.parquet")
    features = pd.read_parquet(art / "a_meter_features.parquet")
    segments = pd.read_parquet(art / "a_segments.parquet")
    profiles = pd.read_parquet(art / "a_segment_profiles.parquet")
    events = pd.read_parquet(art / "a_events_clean.parquet") if (art / "a_events_clean.parquet").exists() else None
    meta = pd.read_parquet(art / "a_meter_meta.parquet") if (art / "a_meter_meta.parquet").exists() else None

    curves = peak_intelligence.group_curves(profiles)
    curves.to_parquet(art / "b_group_curve.parquet", index=False)
    pw = peak_intelligence.peak_windows(curves, 4, iv)
    (art / "b_peak_windows.json").write_text(json.dumps(pw, indent=2))
    detected = next((p for p in pw if p["group"] == "all" and p["day_type"] == "weekday"), None)
    # The peak is decided by the data, not assumed: use the detected weekday system peak.
    if detected:
        if (detected["peak_start"], detected["peak_end"]) != tuple(peak_w):
            print(f"NOTE: detected system peak {detected['peak_start']}-{detected['peak_end']} replaces the "
                  f"config default {peak_w[0]}-{peak_w[1]}.")
        peak_w = [detected["peak_start"], detected["peak_end"]]
    allc = curves[(curves["group"] == "all") & (curves["day_type"] == "weekday")].sort_values("slot")
    spd = 24 * 60 // iv
    sys_kw = allc.set_index("slot")["kw"].reindex(range(spd)).to_numpy(dtype=float)
    dest_w = list(pick_destination(sys_kw, peak_w, cfg["windows"]["offpeak_destinations"], iv))
    print(f"Peak window {peak_w[0]}-{peak_w[1]}, shift destination {dest_w[0]}-{dest_w[1]}")

    pcs_df = peak_intelligence.pcs(interval, segments, peak_w, iv, a.split)
    pcs_df.to_parquet(art / "b_pcs.parquet", index=False)

    prps = scoring.prps(features, segments, pcs_df, curves, window_slots(dest_w, iv), window=a.split)
    prps.to_parquet(art / "b_prps.parquet", index=False)
    (art / "b_prps_weights.json").write_text(json.dumps(scoring.DEFAULT_WEIGHTS, indent=2))

    sens = sensitivity(curves, peak_w, dest_w, iv)
    sens.to_parquet(art / "b_sensitivity.parquet", index=False)

    an = anomaly_detection.detect(interval, segments, profiles, events, night_w, iv)
    an.to_parquet(art / "b_anomalies.parquet", index=False)

    recs = recommendations.build(prps, pcs_df, features, segments, sens, an, meta, dest_w, a.split)
    (art / "b_recommendations.json").write_text(json.dumps(recs, indent=2))

    mpath = art / "manifest.json"
    m = json.loads(mpath.read_text()) if mpath.exists() else {}
    m.update({"contract_version": cfg["contract_version"], "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
              "producer": "B" if m.get("producer") != "mock" else "mock",
              "source_split": m.get("source_split", [a.split]), "interval_minutes": iv,
              "peak_window": list(peak_w), "dest_window": list(dest_w)})
    mpath.write_text(json.dumps(m, indent=2))
    print(f"Module B wrote b_* artifacts to {art}/ ({len(an)} anomaly flags, {len(recs)} recommendations)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
