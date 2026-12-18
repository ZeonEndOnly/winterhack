"""Cleaning with quality flags. Rows are never silently deleted or zero-filled.

dq_flag values: ok, missing, negative, spike, duplicate, register_mismatch.
Values on non-ok rows are kept as-is (or NaN when there is no reading) so a reviewer can see them;
downstream modules use rows flagged ok or register_mismatch.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def detect_interval_minutes(ls: pd.DataFrame) -> int:
    d = (ls.sort_values(["meter_id", "ts"]).groupby("meter_id")["ts"].diff().dropna().dt.total_seconds() / 60)
    d = d[d > 0]
    return int(d.mode().iat[0]) if len(d) else 15


def is_cumulative(ls: pd.DataFrame, sample: int = 50) -> bool:
    """Energy column is a cumulative register if it is non-decreasing for most meters."""
    ids = ls["meter_id"].drop_duplicates().head(sample)
    sub = ls[ls["meter_id"].isin(ids)].sort_values(["meter_id", "ts"])
    d = sub.groupby("meter_id")["kwh"].diff().dropna()
    if d.empty:
        return False
    return (d >= -1e-9).mean() > 0.98 and (d > 1e-9).mean() > 0.5 and sub["kwh"].median() > 20 * d.abs().median()


def dedupe(ls: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Exact duplicates are collapsed (counted); conflicting duplicates keep the first value and are flagged."""
    n0 = len(ls)
    ls = ls.drop_duplicates()
    exact = n0 - len(ls)
    dup_mask = ls.duplicated(["meter_id", "ts"], keep="first")
    conflict_keys = ls.loc[dup_mask, ["meter_id", "ts"]].drop_duplicates()
    ls = ls[~dup_mask].copy()
    ls["_conflict"] = False
    if len(conflict_keys):
        k = pd.MultiIndex.from_frame(conflict_keys)
        ls["_conflict"] = pd.MultiIndex.from_frame(ls[["meter_id", "ts"]]).isin(k)
    return ls, {"exact_duplicates": int(exact), "conflicting_duplicates": int(dup_mask.sum()), "rows_in": int(n0)}


def to_grid(ls: pd.DataFrame, iv: int) -> pd.DataFrame:
    """Reindex each meter to a full interval grid between its first and last reading; gaps become NaN rows."""
    ls = ls.copy()
    ls["ts"] = ls["ts"].dt.floor(f"{iv}min")
    ls = ls.drop_duplicates(["meter_id", "ts"], keep="first")
    span = ls.groupby("meter_id")["ts"].agg(["min", "max"])
    parts = []
    for m, (a, b) in span.iterrows():
        idx = pd.date_range(a, b, freq=f"{iv}min")
        parts.append(pd.DataFrame({"meter_id": m, "ts": idx}))
    grid = pd.concat(parts, ignore_index=True)
    return grid.merge(ls, on=["meter_id", "ts"], how="left")


def cumulative_to_interval(df: pd.DataFrame) -> pd.DataFrame:
    """Turn a cumulative register into interval kWh. A drop to near zero is a register reset (not negative)."""
    df = df.sort_values(["meter_id", "ts"]).copy()
    prev = df.groupby("meter_id")["kwh"].transform(lambda s: s.ffill().shift(1))
    d = df["kwh"] - prev
    reset = (d < 0) & (df["kwh"] < 0.1 * prev)
    d = d.where(~reset, np.nan)        # interval across a reset is unknown
    df["_reset"] = reset
    df["kwh"] = d
    return df


def flag(df: pd.DataFrame, iv: int, spike_mult: float = 8.0) -> pd.DataFrame:
    df = df.copy()
    df["dq_flag"] = "ok"
    df.loc[df["kwh"].isna(), "dq_flag"] = "missing"
    df.loc[df["kwh"] < 0, "dq_flag"] = "negative"
    # spike: far above the meter's own high percentile
    p99 = df[df["kwh"] > 0].groupby("meter_id")["kwh"].quantile(0.99)
    lim = df["meter_id"].map(p99) * spike_mult
    df.loc[(df["dq_flag"] == "ok") & (df["kwh"] > lim), "dq_flag"] = "spike"
    if "_conflict" in df:
        df.loc[df["_conflict"].fillna(False).astype(bool), "dq_flag"] = "duplicate"
    df["avg_kw"] = df["kwh"] * 60 / iv
    return df


def register_check(df: pd.DataFrame, reg: pd.DataFrame | None, tol: float = 0.05, min_kwh: float = 0.5) -> tuple[pd.DataFrame, int]:
    """Compare daily interval kWh with the register's day-to-day difference; flag disagreeing days."""
    if reg is None or reg.empty or "kwh_register" not in reg:
        return df, 0
    r = reg.dropna(subset=["ts", "kwh_register"]).copy()
    r["date"] = r["ts"].dt.normalize()
    r = r.sort_values("ts").groupby(["meter_id", "date"])["kwh_register"].first().reset_index()
    r["reg_day_kwh"] = r.groupby("meter_id")["kwh_register"].shift(-1) - r["kwh_register"]
    df = df.copy()
    df["_date"] = df["ts"].dt.normalize()
    ok = df[df["dq_flag"] == "ok"]
    day = ok.groupby(["meter_id", "_date"])["kwh"].agg(["sum", "count"]).reset_index()
    full = 24 * 60 // int((df["ts"].diff().dt.total_seconds().dropna().mode().iat[0]) / 60)
    day = day[day["count"] == full].merge(r, left_on=["meter_id", "_date"], right_on=["meter_id", "date"])
    day = day[(day["reg_day_kwh"] >= 0) & (day["reg_day_kwh"] > min_kwh)]
    bad = day[(day["sum"] - day["reg_day_kwh"]).abs() > tol * day["reg_day_kwh"]][["meter_id", "_date"]]
    if bad.empty:
        return df.drop(columns="_date"), 0
    key = pd.MultiIndex.from_frame(bad)
    m = pd.MultiIndex.from_frame(df[["meter_id", "_date"]]).isin(key) & (df["dq_flag"] == "ok").to_numpy()
    df.loc[m, "dq_flag"] = "register_mismatch"
    return df.drop(columns="_date"), int(len(bad))


def assign_split(ts: pd.Series, splits: dict) -> pd.Series:
    out = pd.Series(pd.NA, index=ts.index, dtype="object")
    for name, (a, b) in splits.items():
        out[(ts >= pd.Timestamp(a)) & (ts < pd.Timestamp(b) + pd.Timedelta(days=1))] = name
    return out


def clean_load_survey(ls: pd.DataFrame, reg: pd.DataFrame | None, cfg: dict) -> tuple[pd.DataFrame, dict]:
    ls = ls.dropna(subset=["meter_id", "ts"])
    iv = detect_interval_minutes(ls)
    ls, dup = dedupe(ls)
    cumulative = is_cumulative(ls)
    df = to_grid(ls, iv)
    if cumulative:
        df = cumulative_to_interval(df)
    df = flag(df, iv)
    df, n_reg_days = register_check(df, reg, cfg.get("register_tolerance", 0.05))
    for c in ("voltage", "current", "thd", "temperature"):
        if c not in df:
            df[c] = np.nan
    df["split"] = assign_split(df["ts"], cfg["splits"])
    out_of_split = int(df["split"].isna().sum())
    df = df[df["split"].notna()]
    info = {**dup, "interval_minutes": iv, "energy_is_cumulative": bool(cumulative),
            "register_resets": int(df.get("_reset", pd.Series(dtype=bool)).fillna(False).sum()),
            "register_mismatch_days": n_reg_days, "rows_outside_splits": out_of_split}
    cols = ["meter_id", "ts", "kwh", "avg_kw", "voltage", "current", "thd", "temperature", "dq_flag", "split"]
    out = df[cols].reset_index(drop=True)
    for c in cols[2:8]:
        out[c] = out[c].astype(float)
    return out, info
