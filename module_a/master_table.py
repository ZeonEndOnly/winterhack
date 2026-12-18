"""Meter metadata and a single cleaned events table."""
from __future__ import annotations

import pandas as pd

META_COLS = ["meter_id", "has_details", "tariff", "contract_load_kw", "section", "division",
             "transformer_name", "feeder_name", "installation_date"]

POWER_FAIL_WORDS = ("POWER_FAIL", "POWER FAIL", "OUTAGE", "POWERFAIL", "SUPPLY_FAIL")
CATEGORY_RULES = [
    (("POWER", "OUTAGE", "SUPPLY"), "supply"),
    (("VOLT", "CURRENT", "UNBALANCE", "THD", "FREQ"), "power_quality"),
    (("COVER", "MAGNET", "TAMPER", "NEUTRAL", "BYPASS"), "tamper_indication"),
    (("OVERLOAD", "LOAD"), "load"),
]


def meter_meta(meters: pd.Series, details: pd.DataFrame | None) -> pd.DataFrame:
    base = pd.DataFrame({"meter_id": pd.Series(meters).astype(str).unique()})
    if details is None or details.empty:
        out = base.assign(has_details=False)
    else:
        d = details.drop_duplicates("meter_id", keep="last")
        out = base.merge(d, on="meter_id", how="left")
        out["has_details"] = out["meter_id"].isin(d["meter_id"])
    for c in META_COLS:
        if c not in out:
            out[c] = None
    out["contract_load_kw"] = pd.to_numeric(out["contract_load_kw"], errors="coerce")
    out["installation_date"] = pd.to_datetime(out["installation_date"], errors="coerce").dt.date
    for c in ["tariff", "section", "division", "transformer_name", "feeder_name"]:
        out[c] = out[c].where(out[c].notna(), None).astype(object)
        out.loc[out[c].notna(), c] = out.loc[out[c].notna(), c].astype(str)
    return out[META_COLS]


def _category(t: str) -> str:
    u = str(t).upper()
    for words, cat in CATEGORY_RULES:
        if any(w in u for w in words):
            return cat
    return "other"


def events_clean(events: pd.DataFrame | None, power_fail: pd.DataFrame | None) -> pd.DataFrame:
    parts = []
    if events is not None and len(events):
        e = events.copy()
        if "event_type" not in e:
            e["event_type"] = "UNKNOWN"
        parts.append(e)
    if power_fail is not None and len(power_fail):
        p = power_fail.copy()
        p["event_type"] = "POWER_FAIL"
        p["event_category"] = "supply"
        parts.append(p)
    cols = ["meter_id", "event_start", "event_end", "event_type", "event_category", "is_power_fail"]
    if not parts:
        return pd.DataFrame({c: pd.Series(dtype=t) for c, t in zip(
            cols, ["str", "datetime64[ns]", "datetime64[ns]", "str", "str", "bool"])})
    ev = pd.concat(parts, ignore_index=True)
    ev = ev.dropna(subset=["meter_id", "event_start"])
    if "event_end" not in ev:
        ev["event_end"] = pd.NaT
    ev["event_end"] = pd.to_datetime(ev["event_end"], errors="coerce")
    ev.loc[ev["event_end"] < ev["event_start"], "event_end"] = pd.NaT
    ev["event_type"] = ev["event_type"].astype(str).str.strip().str.upper()
    if "event_category" not in ev:
        ev["event_category"] = None
    ev["event_category"] = ev["event_category"].where(ev["event_category"].notna(), ev["event_type"].map(_category))
    ev["is_power_fail"] = ev["event_type"].str.contains("|".join(POWER_FAIL_WORDS), regex=True)
    ev = ev.drop_duplicates(["meter_id", "event_start", "event_type"])
    return ev[cols].sort_values(["meter_id", "event_start"]).reset_index(drop=True)
