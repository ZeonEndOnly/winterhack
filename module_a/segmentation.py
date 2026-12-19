"""K-Means segmentation on train features, plain-language labels from evidence, val assignment, profiles."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

CLUSTER_FEATURES = ["par", "load_factor", "peak_share", "night_ratio", "evening_share", "cv", "weekend_diff"]
SIZE_FEATURE = "avg_kw"   # log-scaled so the biggest users do not dominate


def _matrix(f: pd.DataFrame) -> pd.DataFrame:
    X = f[CLUSTER_FEATURES].copy()
    X["log_avg_kw"] = np.log1p(f[SIZE_FEATURE])
    return X


def choose_k(Xs: np.ndarray, ks=range(3, 9), min_share: float = 0.03, seed: int = 0) -> tuple[int, dict]:
    scores = {}
    for k in ks:
        if k >= len(Xs):
            break
        km = KMeans(k, n_init=10, random_state=seed).fit(Xs)
        sizes = np.bincount(km.labels_) / len(Xs)
        s = float(silhouette_score(Xs, km.labels_, sample_size=min(len(Xs), 5000), random_state=seed))
        scores[k] = {"silhouette": round(s, 4), "min_share": round(float(sizes.min()), 4)}
    ok = {k: v for k, v in scores.items() if v["min_share"] >= min_share} or scores
    best = max(ok, key=lambda k: ok[k]["silhouette"])
    return best, scores


def label_segments(centroids: pd.DataFrame, overall: pd.Series) -> dict[int, tuple[str, str]]:
    """Name each segment from its median features compared with the overall median."""
    labels, used = {}, {}
    for sid, c in centroids.iterrows():
        if c["night_ratio"] >= 1.3:
            name, desc = "Night-dominant", f"Night load {c['night_ratio']:.1f}x the daily average."
        elif c["peak_share"] >= max(0.25, overall["peak_share"] * 1.15) and c["par"] >= overall["par"]:
            name, desc = "Evening peakers", f"{c['peak_share']:.0%} of energy in the peak window, PAR {c['par']:.1f}."
        elif c["load_factor"] >= 0.55 and c["avg_kw"] >= overall["avg_kw"]:
            name, desc = "High base load", f"Flat, high load (load factor {c['load_factor']:.2f}, {c['avg_kw']:.2f} kW avg)."
        elif c["avg_kw"] <= overall["avg_kw"] * 0.7:
            name, desc = "Low users", f"Small load ({c['avg_kw']:.2f} kW avg)."
        elif c["weekend_diff"] >= 0.2:
            name, desc = "Weekend-heavy", f"Weekend load {c['weekend_diff']:+.0%} vs weekdays."
        else:
            name, desc = "Mixed daytime users", f"Moderate load spread across the day (PAR {c['par']:.1f})."
        labels[sid] = (name, desc)
        used.setdefault(name, []).append(sid)
    # Same name twice: tell them apart by size instead of "2", "3" (heaviest first).
    for name, sids in used.items():
        if len(sids) > 1:
            order = sorted(sids, key=lambda s: -float(centroids.loc[s, "avg_kw"]))
            tags = ["heavier use", "lighter use"] if len(order) == 2 else [f"size rank {i + 1}" for i in range(len(order))]
            for s, tag in zip(order, tags):
                labels[s] = (f"{name}, {tag}", labels[s][1])
    return labels


def run(features: pd.DataFrame, min_coverage: float = 0.5, seed: int = 0):
    tr = features[(features["window"] == "train") & (features["coverage"] >= min_coverage)].dropna(
        subset=CLUSTER_FEATURES + [SIZE_FEATURE])
    X = _matrix(tr)
    scaler = StandardScaler().fit(X)
    Xs = scaler.transform(X)
    k, scores = choose_k(Xs, seed=seed)
    km = KMeans(k, n_init=20, random_state=seed).fit(Xs)
    tr = tr.assign(segment_id=km.labels_)
    cent = tr.groupby("segment_id")[CLUSTER_FEATURES + [SIZE_FEATURE]].median()
    names = label_segments(cent, tr[CLUSTER_FEATURES + [SIZE_FEATURE]].median())
    sil = silhouette_score(Xs, km.labels_, sample_size=min(len(Xs), 5000), random_state=seed)

    seg_rows = []
    for window in ("train", "val"):
        f = features[features["window"] == window].dropna(subset=CLUSTER_FEATURES + [SIZE_FEATURE])
        if f.empty:
            continue
        Z = scaler.transform(_matrix(f))
        d = km.transform(Z)
        lab = d.argmin(1)
        ds = np.sort(d, 1)
        conf = 1 - ds[:, 0] / np.maximum(ds[:, 1], 1e-9)     # margin to the 2nd-nearest centroid
        conf = conf * f["coverage"].clip(0, 1).to_numpy()
        seg_rows.append(pd.DataFrame({"meter_id": f["meter_id"].to_numpy(), "window": window,
                                      "segment_id": lab.astype("int64"),
                                      "segment_label": [names[s][0] for s in lab],
                                      "dist_to_centroid": ds[:, 0], "assign_confidence": np.clip(conf, 0, 1)}))
    segs = pd.concat(seg_rows, ignore_index=True)
    piv = segs.pivot_table(index="meter_id", columns="window", values="segment_id", aggfunc="first")
    stability = float((piv["train"] == piv["val"]).mean()) if {"train", "val"} <= set(piv.columns) else None

    summary = []
    for sid in range(k):
        m = tr[tr["segment_id"] == sid]
        kf = m[["avg_kw", "par", "peak_share", "night_ratio", "load_factor"]].median().round(3)
        summary.append({"segment_id": int(sid), "segment_label": names[sid][0], "description": names[sid][1],
                        "n_meters": int(len(m)), "key_features": {k_: (None if pd.isna(v) else float(v)) for k_, v in kf.items()},
                        "silhouette": round(float(sil), 4)})
    report = {"k": int(k), "k_scores": scores, "silhouette": round(float(sil), 4), "train_val_stability": stability,
              "meters_clustered": int(len(tr))}
    return segs, summary, report


def profiles(interval: pd.DataFrame, segs: pd.DataFrame, iv: int, split: str = "train") -> pd.DataFrame:
    iv_ = interval[(interval["split"] == split) & interval["dq_flag"].isin(["ok", "register_mismatch"])]
    s = segs[segs["window"] == split].set_index("meter_id")
    d = iv_[iv_["meter_id"].isin(s.index)].copy()
    d["segment_id"] = d["meter_id"].map(s["segment_id"])
    d["slot"] = (d["ts"].dt.hour * 60 + d["ts"].dt.minute) // iv
    d["day_type"] = np.where(d["ts"].dt.dayofweek >= 5, "weekend", "weekday")
    pm = d.groupby(["segment_id", "day_type", "slot", "meter_id"])["avg_kw"].mean().reset_index()
    p = pm.groupby(["segment_id", "day_type", "slot"])["avg_kw"].agg(
        mean_kw="mean", p25_kw=lambda x: x.quantile(.25), p75_kw=lambda x: x.quantile(.75),
        total_kw="sum", n_meters="count").reset_index()
    lab = s.groupby("segment_id")["segment_label"].first()
    p["segment_label"] = p["segment_id"].map(lab)
    p = p.astype({"segment_id": "int64", "slot": "int64", "n_meters": "int64"})
    return p[["segment_id", "segment_label", "day_type", "slot", "mean_kw", "p25_kw", "p75_kw", "total_kw", "n_meters"]]
