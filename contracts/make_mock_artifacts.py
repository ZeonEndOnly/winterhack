"""Write realistic fake artifacts for every a_* and b_* file in the contract.

~200 meters in 4 segments with distinct daily shapes (evening peak, night-dominant,
flat low, high base), a few anomalies and 5 recommendations. All numbers are derived
from the generated interval data, so totals line up across files.

Usage: python contracts/make_mock_artifacts.py [--out artifacts/] [--meters 200] [--seed 7]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from contracts import schemas as S  # noqa: E402

SEGMENTS = {
    0: ("Evening peakers", "Most use falls 18:00-22:00, low during the day."),
    1: ("Night-dominant", "Heavy use after 23:00, e.g. cooling or water heating overnight."),
    2: ("Flat low users", "Small, steady load across the day."),
    3: ("High base load", "Large always-on load with a mild daytime bump."),
}
SEG_SHARE = [0.40, 0.20, 0.25, 0.15]
# sample of days per split keeps the mock small but covers all three splits
SPLIT_DAYS = {
    "train": pd.date_range("2026-07-01", periods=21, freq="D"),
    "val": pd.date_range("2026-08-01", periods=7, freq="D"),
    "test": pd.date_range("2026-10-01", periods=7, freq="D"),
}


def hhmm_to_slot(s: str, interval: int) -> int:
    h, m = map(int, s.split(":"))
    return (h * 60 + m) // interval


def window_slots(win, interval: int, spd: int) -> np.ndarray:
    a, b = hhmm_to_slot(win[0], interval), hhmm_to_slot(win[1], interval)
    return np.arange(a, b) if b > a else np.r_[np.arange(a, spd), np.arange(0, b)]


def base_shape(seg: int, spd: int) -> np.ndarray:
    h = np.arange(spd) * 24 / spd
    bump = lambda c, w, a: a * np.exp(-0.5 * ((h - c) / w) ** 2)  # noqa: E731
    if seg == 0:
        return 0.25 + bump(7.5, 1.2, 0.4) + bump(20, 1.6, 1.6)
    if seg == 1:
        return 0.3 + bump(1.5, 2.0, 1.4) + bump(24.5, 1.5, 1.0) + bump(20, 1.5, 0.3)
    if seg == 2:
        return 0.2 + bump(8, 2, 0.08) + bump(20, 2, 0.12)
    return 1.4 + bump(13, 3, 0.5) + bump(20, 2, 0.4)


def make(out: Path, n_meters: int, seed: int) -> None:
    rng = np.random.default_rng(seed)
    cfg = S.load_config()
    iv, spd = cfg["interval_minutes"], cfg["slots_per_day"]
    peak_slots = window_slots(cfg["windows"]["peak"], iv, spd)
    night_slots = window_slots(cfg["windows"]["night"], iv, spd)
    eve_slots = window_slots(cfg["windows"]["evening"], iv, spd)
    out.mkdir(parents=True, exist_ok=True)

    meters = [f"MTR{rng.integers(10**7, 10**8)}X{i:03d}" for i in range(n_meters)]
    seg_of = rng.choice(4, size=n_meters, p=SEG_SHARE)
    scale = rng.lognormal(0, 0.25, n_meters)

    # ---------- a_interval_clean ----------
    rows = []
    for split, days in SPLIT_DAYS.items():
        for d in days:
            weekend = d.dayofweek >= 5
            ts = d + pd.to_timedelta(np.arange(spd) * iv, unit="min")
            temp = 28 + 4 * np.sin((np.arange(spd) / spd - 0.35) * 2 * np.pi) + rng.normal(0, 0.5, spd)
            for i, m in enumerate(meters):
                kw = base_shape(seg_of[i], spd) * scale[i] * (1.12 if weekend else 1.0)
                kw = np.clip(kw * rng.normal(1, 0.12, spd), 0.02, None)
                rows.append(pd.DataFrame({
                    "meter_id": m, "ts": ts, "avg_kw": kw, "kwh": kw * iv / 60,
                    "voltage": rng.normal(232, 4, spd), "current": kw * 1000 / 230 + rng.normal(0, 0.1, spd),
                    "thd": rng.gamma(2, 1.5, spd), "temperature": temp, "split": split,
                }))
    iv_df = pd.concat(rows, ignore_index=True)
    iv_df["dq_flag"] = "ok"
    # sprinkle quality issues (never zero-filled: missing stays NaN)
    n = len(iv_df)
    miss = rng.choice(n, n // 200, replace=False)
    iv_df.loc[miss, ["kwh", "avg_kw"]] = np.nan
    iv_df.loc[miss, "dq_flag"] = "missing"
    spk = rng.choice(n, n // 2000, replace=False)
    iv_df.loc[spk, "avg_kw"] *= 8
    iv_df.loc[spk, "kwh"] = iv_df.loc[spk, "avg_kw"] * iv / 60
    iv_df.loc[spk, "dq_flag"] = "spike"
    iv_df.loc[rng.choice(n, 40, replace=False), "dq_flag"] = "register_mismatch"
    # anomaly injection: one meter gets sustained night load in test, one drops to near zero
    night_m, drop_m = meters[5 % n_meters], meters[17 % n_meters]
    test_mask = iv_df["split"] == "test"
    slot_of = ((iv_df["ts"].dt.hour * 60 + iv_df["ts"].dt.minute) // iv).to_numpy()
    nm = test_mask & (iv_df["meter_id"] == night_m) & np.isin(slot_of, night_slots)
    iv_df.loc[nm, "avg_kw"] += 2.5
    dm = test_mask & (iv_df["meter_id"] == drop_m) & (iv_df["ts"] >= "2026-10-04")
    iv_df.loc[dm, "avg_kw"] *= 0.05
    iv_df.loc[nm | dm, "kwh"] = iv_df.loc[nm | dm, "avg_kw"] * iv / 60
    iv_df["meter_id"] = iv_df["meter_id"].astype(str)
    iv_df = iv_df[list(S.PARQUET_SCHEMAS["a_interval_clean.parquet"])]
    iv_df.to_parquet(out / "a_interval_clean.parquet", index=False)

    # ---------- a_meter_meta (partial coverage: ~60% have details) ----------
    has = rng.random(n_meters) < 0.6
    meta = pd.DataFrame({
        "meter_id": meters, "has_details": has,
        "tariff": np.where(has, rng.choice(["LT-1 Domestic", "LT-2 Commercial"], n_meters, p=[0.85, 0.15]), None),
        "contract_load_kw": np.where(has, rng.choice([1, 2, 3, 5, 7.5], n_meters), np.nan),
        "section": np.where(has, rng.choice(["S-North", "S-East", "S-Central"], n_meters), None),
        "division": np.where(has, "DIV-01", None),
        "transformer_name": np.where(has, [f"DT-{k:02d}" for k in rng.integers(1, 9, n_meters)], None),
        "feeder_name": np.where(has, [f"FDR-{k}" for k in rng.integers(1, 4, n_meters)], None),
        "installation_date": pd.to_datetime(np.where(has, "2023-04-01", None)).date,
    })
    meta.loc[~has, "installation_date"] = None
    meta.to_parquet(out / "a_meter_meta.parquet", index=False)

    # ---------- a_events_clean ----------
    ev_n = 120
    ev_m = np.array(rng.choice(meters, ev_n), dtype=object)
    ev_m[:6] = drop_m  # the dropping meter has power-fail events
    start = pd.to_datetime("2026-07-01") + pd.to_timedelta(rng.integers(0, 120 * 24 * 60, ev_n), unit="min")
    start = start.to_numpy().copy()
    start[:6] = pd.date_range("2026-10-04 02:00", periods=6, freq="7h").to_numpy()
    types = np.array(rng.choice(["POWER_FAIL", "VOLTAGE_LOW", "COVER_OPEN", "OVERLOAD"], ev_n, p=[0.4, 0.3, 0.1, 0.2]), dtype=object)
    types[:6] = "POWER_FAIL"
    dur = pd.to_timedelta(rng.integers(5, 240, ev_n), unit="min")
    end = pd.Series(pd.to_datetime(start) + dur)
    end[rng.random(ev_n) < 0.1] = pd.NaT
    events = pd.DataFrame({
        "meter_id": ev_m.astype(str), "event_start": pd.to_datetime(start), "event_end": end,
        "event_type": types,
        "event_category": pd.Series(types).map({"POWER_FAIL": "supply", "VOLTAGE_LOW": "power_quality",
                                                "COVER_OPEN": "tamper_indication", "OVERLOAD": "load"}),
        "is_power_fail": types == "POWER_FAIL",
    })
    events.to_parquet(out / "a_events_clean.parquet", index=False)

    # ---------- a_meter_features ----------
    iv_df["slot"] = slot_of
    iv_df["date"] = iv_df["ts"].dt.normalize()
    iv_df["day_type"] = np.where(iv_df["ts"].dt.dayofweek >= 5, "weekend", "weekday")
    feats = []
    ev_counts = events.groupby("meter_id").size()
    for wname, sub in [("train", iv_df[iv_df.split == "train"]), ("val", iv_df[iv_df.split == "val"]),
                       ("2026-07", iv_df[iv_df.ts.dt.strftime("%Y-%m") == "2026-07"])]:
        ok = sub[sub.dq_flag.isin(["ok", "register_mismatch"])]
        g = ok.groupby("meter_id")
        n_days = sub["date"].nunique()
        tot = g["kwh"].sum()
        f = pd.DataFrame({
            "avg_kw": g["avg_kw"].mean(), "peak_kw": g["avg_kw"].quantile(0.99),
            "cv": g["avg_kw"].std() / g["avg_kw"].mean(),
            "voltage_iqr": g["voltage"].quantile(0.75) - g["voltage"].quantile(0.25),
            "current_iqr": g["current"].quantile(0.75) - g["current"].quantile(0.25),
            "thd_median": g["thd"].median(), "temp_median": g["temperature"].median(),
        })
        f["par"] = f.peak_kw / f.avg_kw
        f["load_factor"] = f.avg_kw / f.peak_kw
        f["peak_share"] = ok[ok.slot.isin(peak_slots)].groupby("meter_id")["kwh"].sum() / tot
        f["evening_share"] = ok[ok.slot.isin(eve_slots)].groupby("meter_id")["kwh"].sum() / tot
        f["night_ratio"] = ok[ok.slot.isin(night_slots)].groupby("meter_id")["avg_kw"].mean() / f.avg_kw
        wk = ok.groupby(["meter_id", "day_type"])["avg_kw"].mean().unstack()
        f["weekend_diff"] = (wk["weekend"] - wk["weekday"]) / wk["weekday"] if "weekend" in wk else np.nan
        f["event_rate"] = ev_counts.reindex(f.index).fillna(0) / max(n_days, 1)
        f["coverage"] = g.size() / (n_days * spd)
        f["n_valid_days"] = ok.groupby("meter_id")["date"].nunique().astype("int64")
        f = f.reset_index()
        f["window"] = wname
        feats.append(f)
    features = pd.concat(feats, ignore_index=True)[list(S.PARQUET_SCHEMAS["a_meter_features.parquet"])]
    features.to_parquet(out / "a_meter_features.parquet", index=False)

    # ---------- a_segments ----------
    segs = []
    for wname in ["train", "val"]:
        segs.append(pd.DataFrame({
            "meter_id": meters, "window": wname, "segment_id": seg_of.astype("int64"),
            "segment_label": [SEGMENTS[s][0] for s in seg_of],
            "dist_to_centroid": rng.gamma(2, 0.4, n_meters),
            "assign_confidence": np.clip(rng.beta(8, 2, n_meters), 0, 1),
        }))
    pd.concat(segs, ignore_index=True).to_parquet(out / "a_segments.parquet", index=False)

    # ---------- a_segment_profiles (train only) ----------
    seg_map = pd.Series(seg_of, index=meters)
    tr = iv_df[(iv_df.split == "train") & iv_df.avg_kw.notna()].copy()
    tr["segment_id"] = tr.meter_id.map(seg_map)
    per_meter = tr.groupby(["segment_id", "day_type", "slot", "meter_id"])["avg_kw"].mean().reset_index()
    prof = per_meter.groupby(["segment_id", "day_type", "slot"])["avg_kw"].agg(
        mean_kw="mean", p25_kw=lambda s: s.quantile(0.25), p75_kw=lambda s: s.quantile(0.75),
        total_kw="sum", n_meters="count").reset_index()
    prof["segment_label"] = prof.segment_id.map(lambda s: SEGMENTS[s][0])
    prof["segment_id"] = prof.segment_id.astype("int64")
    prof["slot"] = prof.slot.astype("int64")
    prof["n_meters"] = prof.n_meters.astype("int64")
    prof = prof[list(S.PARQUET_SCHEMAS["a_segment_profiles.parquet"])]
    prof.to_parquet(out / "a_segment_profiles.parquet", index=False)

    # ---------- a_segment_summary.json ----------
    trf = features[features.window == "train"].set_index("meter_id")
    summary = []
    for sid, (label, desc) in SEGMENTS.items():
        ids = [m for m, s in zip(meters, seg_of) if s == sid]
        kf = trf.loc[ids, ["avg_kw", "par", "peak_share", "night_ratio", "load_factor"]].median().round(3)
        summary.append({"segment_id": sid, "segment_label": label, "description": desc,
                        "n_meters": len(ids), "key_features": kf.to_dict(), "silhouette": round(float(rng.uniform(0.3, 0.55)), 3)})
    (out / "a_segment_summary.json").write_text(json.dumps(summary, indent=2))

    # ---------- a_data_quality.json ----------
    fc = iv_df.dq_flag.value_counts().to_dict()
    dq = {"rows": int(len(iv_df)), "meters": n_meters,
          "date_range": [str(iv_df.ts.min()), str(iv_df.ts.max())],
          "missing_pct": round(100 * fc.get("missing", 0) / len(iv_df), 3),
          "duplicate_pct": 0.0, "flag_counts": {k: int(v) for k, v in fc.items()},
          "meters_with_details": int(has.sum()), "meters_with_load_survey": n_meters}
    (out / "a_data_quality.json").write_text(json.dumps(dq, indent=2))

    # ---------- b_group_curve ----------
    gc = prof.groupby(["day_type", "slot"])["total_kw"].sum().reset_index().rename(columns={"total_kw": "kw"})
    gc["group"] = "all"
    sc = prof[["segment_id", "day_type", "slot", "total_kw"]].rename(columns={"total_kw": "kw"})
    sc["group"] = "seg_" + sc.segment_id.astype(str)
    curve = pd.concat([gc, sc.drop(columns="segment_id")], ignore_index=True)[["group", "day_type", "slot", "kw"]]
    curve.to_parquet(out / "b_group_curve.parquet", index=False)

    # ---------- b_peak_windows.json ----------
    def slot_hhmm(s: int) -> str:
        mins = (int(s) % spd) * iv
        return f"{mins // 60:02d}:{mins % 60:02d}"

    pw = []
    for (grp, dt), c in curve.groupby(["group", "day_type"]):
        kw = c.sort_values("slot").kw.to_numpy()
        hours = 4 * 60 // iv
        roll = np.array([kw[np.arange(i, i + hours) % spd].mean() for i in range(spd)])
        st = int(roll.argmax())
        pw.append({"group": grp, "day_type": dt, "peak_start": slot_hhmm(st), "peak_end": slot_hhmm(st + hours),
                   "peak_kw": round(float(kw.max()), 2), "avg_kw": round(float(kw.mean()), 2),
                   "par": round(float(kw.max() / kw.mean()), 3)})
    (out / "b_peak_windows.json").write_text(json.dumps(pw, indent=2))

    # ---------- b_pcs ----------
    pk = tr[tr.slot.isin(peak_slots)]
    mk = pk.groupby("meter_id")["kwh"].sum()
    mpcs = pd.DataFrame({"level": "meter", "id": mk.index.astype(str), "segment_id": mk.index.map(seg_map).astype("int64"),
                         "peak_kwh": mk.values, "pcs_pct": 100 * mk.values / mk.sum()})
    sk = mpcs.groupby("segment_id")["peak_kwh"].sum()
    spcs = pd.DataFrame({"level": "segment", "id": "seg_" + sk.index.astype(str), "segment_id": sk.index.astype("int64"),
                         "peak_kwh": sk.values, "pcs_pct": 100 * sk.values / sk.sum()})
    pd.concat([spcs, mpcs], ignore_index=True).to_parquet(out / "b_pcs.parquet", index=False)

    # ---------- b_prps + weights ----------
    w = {"w_peak_share": 0.35, "w_peakiness": 0.2, "w_shift_opportunity": 0.25, "w_stability": 0.1,
         "w_data_confidence": 0.1, "notes": "Mock weights. Each part is min-max normalised across segments."}
    (out / "b_prps_weights.json").write_text(json.dumps(w, indent=2))
    seg_f = trf.assign(segment_id=trf.index.map(seg_map)).groupby("segment_id").agg(
        ps=("peak_share", "median"), par=("par", "median"), cv=("cv", "median"), cov=("coverage", "mean"))
    seg_f["shift"] = seg_f.ps * spcs.set_index("segment_id").pcs_pct / 100
    nz = lambda s: (s - s.min()) / (s.max() - s.min()) if s.max() > s.min() else s * 0 + 0.5  # noqa: E731
    prps = pd.DataFrame({
        "segment_id": seg_f.index.astype("int64"), "segment_label": [SEGMENTS[s][0] for s in seg_f.index],
        "peak_share_n": nz(seg_f.ps).values, "peakiness_n": nz(seg_f.par).values,
        "shift_opportunity_n": nz(seg_f["shift"]).values, "stability_n": nz(-seg_f.cv).values,
        "data_confidence_n": nz(seg_f["cov"]).values,
    })
    prps["prps"] = (w["w_peak_share"] * prps.peak_share_n + w["w_peakiness"] * prps.peakiness_n +
                    w["w_shift_opportunity"] * prps.shift_opportunity_n + w["w_stability"] * prps.stability_n +
                    w["w_data_confidence"] * prps.data_confidence_n)
    prps["rank"] = prps.prps.rank(ascending=False, method="first").astype("int64")
    prps.sort_values("rank").to_parquet(out / "b_prps.parquet", index=False)

    # ---------- b_sensitivity (simple mock shift, B replaces with simulate()) ----------
    dest = window_slots(cfg["windows"]["offpeak_destinations"][0], iv, spd)
    sens = []
    for sid in range(4):
        c = curve[(curve.group == "all") & (curve.day_type == "weekday")].sort_values("slot").kw.to_numpy()
        s = curve[(curve.group == f"seg_{sid}") & (curve.day_type == "weekday")].sort_values("slot").kw.to_numpy()
        for pct in (5.0, 10.0, 15.0):
            moved = s[peak_slots] * pct / 100
            new = c.copy()
            new[peak_slots] -= moved
            new[dest] += moved.sum() / len(dest)
            red = c.max() - new.max()
            sens.append({"segment_id": sid, "shift_pct": pct, "peak_reduction_kw": red,
                         "peak_reduction_pct": 100 * red / c.max(), "energy_shifted_kwh": moved.sum() * iv / 60})
    pd.DataFrame(sens).astype({"segment_id": "int64"}).to_parquet(out / "b_sensitivity.parquet", index=False)

    # ---------- b_anomalies ----------
    an = pd.DataFrame([
        {"meter_id": night_m, "date": pd.Timestamp("2026-10-02"), "flag_type": "sustained_night_load", "score": 0.91,
         "evidence": "Night (23:00-05:00) mean load 3.1x its train baseline for 6 nights", "related_events": 0},
        {"meter_id": drop_m, "date": pd.Timestamp("2026-10-04"), "flag_type": "sudden_decrease", "score": 0.88,
         "evidence": "Daily kWh fell 95% vs prior 7-day median; 6 power-fail events same day", "related_events": 6},
        {"meter_id": meters[33 % n_meters], "date": pd.Timestamp("2026-07-12"), "flag_type": "missing_block", "score": 0.55,
         "evidence": "5 consecutive intervals missing", "related_events": 0},
        {"meter_id": meters[41 % n_meters], "date": pd.Timestamp("2026-07-18"), "flag_type": "register_inconsistency", "score": 0.47,
         "evidence": "Interval kWh sum differs from register delta by 4.2%", "related_events": 1},
        {"meter_id": meters[60 % n_meters], "date": pd.Timestamp("2026-08-03"), "flag_type": "unusual_profile", "score": 0.62,
         "evidence": "Daily shape far from its segment centroid (z=3.4)", "related_events": 0},
        {"meter_id": meters[77 % n_meters], "date": pd.Timestamp("2026-08-05"), "flag_type": "sudden_increase", "score": 0.66,
         "evidence": "Daily kWh up 140% vs prior 7-day median", "related_events": 0},
    ])
    an["date"] = an["date"].dt.date
    an["related_events"] = an.related_events.astype("int64")
    an["status"] = "requires review"
    an.to_parquet(out / "b_anomalies.parquet", index=False)

    # ---------- b_recommendations.json ----------
    top = prps.sort_values("rank").iloc[0]
    s10 = pd.DataFrame(sens).query("segment_id == @top.segment_id and shift_pct == 10").iloc[0]
    pcs_top = float(spcs.set_index("segment_id").loc[top.segment_id, "pcs_pct"])
    base_note = f"Coverage {dq['meters_with_details']}/{n_meters} meters have consumer details. Mock data."
    recs = [
        {"rec_id": "R1", "priority": 1, "target_segment_id": int(top.segment_id), "target_label": top.segment_label,
         "evidence": [f"Contributes {pcs_top:.1f}% of peak-window energy", f"PRPS rank 1 ({top.prps:.2f})"],
         "action": "Offer a time-of-day incentive to shift evening appliance use to 10:00-16:00.",
         "estimated_effect": {"peak_kw": round(float(s10.peak_reduction_kw), 2), "shifted_kwh": round(float(s10.energy_shifted_kwh), 2), "inr_or_null": None},
         "confidence": "medium", "assumptions": ["10% of peak-window energy shifts", "Full participation"],
         "data_quality_note": base_note},
        {"rec_id": "R2", "priority": 2, "target_segment_id": 1, "target_label": SEGMENTS[1][0],
         "evidence": ["Night load already high; little evening overlap"], "action": "No peak action; monitor night load trend.",
         "estimated_effect": {"peak_kw": 0.0, "shifted_kwh": 0.0, "inr_or_null": None}, "confidence": "high",
         "assumptions": ["Night window 23:00-05:00 is off-peak"], "data_quality_note": base_note},
        {"rec_id": "R3", "priority": 3, "target_segment_id": 3, "target_label": SEGMENTS[3][0],
         "evidence": ["High base load across all hours"], "action": "Energy-efficiency audit for always-on equipment.",
         "estimated_effect": {"peak_kw": None, "shifted_kwh": None, "inr_or_null": None}, "confidence": "low",
         "assumptions": ["Base load is reducible, not shiftable"], "data_quality_note": base_note},
        {"rec_id": "R4", "priority": 4, "target_segment_id": 2, "target_label": SEGMENTS[2][0],
         "evidence": ["Smallest peak contribution"], "action": "No targeted action.",
         "estimated_effect": {"peak_kw": 0.0, "shifted_kwh": 0.0, "inr_or_null": None}, "confidence": "high",
         "assumptions": [], "data_quality_note": base_note},
        {"rec_id": "R5", "priority": 5, "target_segment_id": int(seg_map[drop_m]), "target_label": "Flagged meters",
         "evidence": [f"{len(an)} meters flagged, 2 with high scores"], "action": "Field review of flagged meters (requires review, not a finding).",
         "estimated_effect": {"peak_kw": None, "shifted_kwh": None, "inr_or_null": None}, "confidence": "medium",
         "assumptions": ["Flags are statistical screens only"], "data_quality_note": base_note},
    ]
    (out / "b_recommendations.json").write_text(json.dumps(recs, indent=2))

    # ---------- manifest ----------
    manifest = {"contract_version": cfg["contract_version"], "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "producer": "mock", "source_split": ["train", "val", "test"], "interval_minutes": iv}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"Wrote mock artifacts for {n_meters} meters to {out}/")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="artifacts/")
    ap.add_argument("--meters", type=int, default=200)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    make(Path(a.out), a.meters, a.seed)
