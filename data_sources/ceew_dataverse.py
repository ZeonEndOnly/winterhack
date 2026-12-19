"""Fetch the CEEW public smart-meter dataset (Mathura + Bareilly, Uttar Pradesh) and write it as Module A raw tables.

Source: Agrawal, S., Mani, S., Jain, A., Ganesan, K. "High frequency smart meter data from two districts in India
(Mathura and Bareilly)". Council on Energy, Environment and Water (CEEW). Harvard Dataverse, doi:10.7910/DVN/GOCHJH.
Licence: CC0 1.0. Readings every 3 minutes: interval kWh, average voltage, average current, frequency.

What this script does, and nothing more:
  * keeps one window of dates (default: winter, 2 Jan to 28 Feb 2021);
  * sums 3-minute kWh into 15-minute slots, and leaves a slot EMPTY (NaN) unless all five readings exist,
    so gaps stay gaps for Module A's quality flags (never zero-filled);
  * turns runs of zero voltage (no supply) into power-fail events;
  * masks meter ids (MH01 -> M-xxxx) so the dashboard never shows the source ids.

    python data_sources/ceew_dataverse.py                 # download + convert into data/
    python data_sources/ceew_dataverse.py --start 2021-01-02 --end 2021-03-01
"""
from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DOI = "doi:10.7910/DVN/GOCHJH"
FILES = {  # Harvard Dataverse datafile ids for the 2021 interval files
    "Mathura": 5425312,
    "Bareilly": 5425314,
}
URL = "https://dataverse.harvard.edu/api/access/datafile/{fid}?format=original"


def download(cache: Path) -> dict[str, Path]:
    cache.mkdir(parents=True, exist_ok=True)
    out = {}
    for city, fid in FILES.items():
        p = cache / f"ceew_{city.lower()}_2021.csv"
        if not p.exists() or p.stat().st_size == 0:
            print(f"Downloading {city} 2021 from Harvard Dataverse ({DOI}) ...")
            urllib.request.urlretrieve(URL.format(fid=fid), p)  # noqa: S310 (fixed https host)
        out[city] = p
    return out


def mask(meter: str) -> str:
    return "M-" + hashlib.sha256(f"ceew:{meter}".encode()).hexdigest()[:6]


def splits(start: str, end: str) -> dict:
    """Last week = test, the week before = validation, the rest = training (by date, no leakage)."""
    s, e = pd.Timestamp(start), pd.Timestamp(end) - pd.Timedelta(days=1)
    d = lambda t: t.strftime("%Y-%m-%d")  # noqa: E731
    return {"train": [d(s), d(e - pd.Timedelta(days=14))], "val": [d(e - pd.Timedelta(days=13)), d(e - pd.Timedelta(days=7))],
            "test": [d(e - pd.Timedelta(days=6)), d(e)]}


def convert(paths: dict[str, Path], start: str, end: str, data_dir: Path) -> dict:
    frames = []
    for city, p in paths.items():
        d = pd.read_csv(p, parse_dates=["x_Timestamp"])
        d = d[(d["x_Timestamp"] >= start) & (d["x_Timestamp"] < end)].copy()
        d["city"] = city
        frames.append(d)
    raw = pd.concat(frames, ignore_index=True).rename(columns={
        "x_Timestamp": "ts3", "t_kWh": "kwh", "z_Avg Voltage (Volt)": "voltage", "z_Avg Current (Amp)": "current",
        "meter": "src_meter"})
    raw = raw.drop_duplicates(["src_meter", "ts3"])
    raw["meter_id"] = raw["src_meter"].map(mask)

    # 15-minute load survey: a slot counts only when all five 3-minute readings are present.
    raw["ts"] = raw["ts3"].dt.floor("15min")
    g = raw.groupby(["meter_id", "ts"])
    ls = g.agg(kwh=("kwh", "sum"), n=("kwh", "count"), voltage=("voltage", "mean"), current=("current", "mean")).reset_index()
    ls.loc[ls["n"] < 5, ["kwh", "voltage", "current"]] = float("nan")
    ls = ls.drop(columns="n")

    # Power-fail events: consecutive 3-minute readings with zero voltage.
    raw = raw.sort_values(["meter_id", "ts3"])
    off = raw["voltage"] <= 0
    brk = (off != off.shift()) | (raw["meter_id"] != raw["meter_id"].shift()) | (raw["ts3"].diff() != pd.Timedelta("3min"))
    raw["run"] = brk.cumsum()
    pf = (raw[off].groupby("run").agg(meter_id=("meter_id", "first"), event_start=("ts3", "min"), event_end=("ts3", "max"))
          .reset_index(drop=True))
    pf["event_end"] = pf["event_end"] + pd.Timedelta("3min")

    details = (raw.groupby("meter_id")["city"].first().rename("division").reset_index())

    data_dir.mkdir(parents=True, exist_ok=True)
    ls.to_parquet(data_dir / "meter_load_survey.parquet", index=False)
    pf.to_parquet(data_dir / "meter_power_fail_events.parquet", index=False)
    details.to_parquet(data_dir / "consumer_details.parquet", index=False)
    info = {
        "source": "CEEW smart meter data, Mathura and Bareilly (Uttar Pradesh), Harvard Dataverse",
        "doi": DOI, "licence": "CC0 1.0",
        "window": [start, (pd.Timestamp(end) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")],
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "meters": int(ls["meter_id"].nunique()), "slots": int(len(ls)), "empty_slots": int(ls["kwh"].isna().sum()),
        "power_fail_events": int(len(pf)), "resampled_from_minutes": 3, "interval_minutes": 15,
        "splits": splits(start, end),
    }
    (data_dir / "SOURCE.json").write_text(json.dumps(info, indent=2))
    return info


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2021-01-02")
    ap.add_argument("--end", default="2021-03-01")
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--cache", default=str(ROOT / "data" / "_download"))
    a = ap.parse_args()
    print(json.dumps(convert(download(Path(a.cache)), a.start, a.end, Path(a.data)), indent=2))


if __name__ == "__main__":
    main()
