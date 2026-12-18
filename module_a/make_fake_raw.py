"""Write small synthetic raw tables into data/ so Module A can be tested without the real data.

Deliberately messy: cumulative energy with a register reset, exact and conflicting duplicates,
a negative interval, a spike, a missing block, and partial consumer details.
Column names use the aliases in raw_columns.yaml (e.g. meter_no, reading_datetime).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def shape(kind: int, h: np.ndarray) -> np.ndarray:
    b = lambda c, w, a: a * np.exp(-0.5 * ((h - c) / w) ** 2)  # noqa: E731
    return [0.25 + b(7.5, 1.2, .4) + b(20, 1.6, 1.6), 0.3 + b(1.5, 2, 1.4) + b(24.5, 1.5, 1.0),
            0.2 + b(20, 2, .12), 1.4 + b(13, 3, .5) + b(20, 2, .4)][kind]


def make(out: Path, n: int = 40, seed: int = 1, days: tuple[str, str] = ("2026-06-20", "2026-10-10")) -> None:
    rng = np.random.default_rng(seed)
    out.mkdir(parents=True, exist_ok=True)
    meters = [f"M{100000 + i}" for i in range(n)]
    kinds = rng.choice(4, n, p=[.4, .2, .25, .15])
    ts = pd.date_range(days[0], days[1], freq="15min", inclusive="left")
    h = (ts.hour + ts.minute / 60).to_numpy()
    rows = []
    for i, m in enumerate(meters):
        kw = np.clip(shape(kinds[i], h) * rng.lognormal(0, .25) * rng.normal(1, .12, len(ts)), .02, None)
        kwh = kw * .25
        cum = 1000 + np.cumsum(kwh)
        df = pd.DataFrame({"meter_no": m, "reading_datetime": ts, "cumulative_kwh": cum,
                           "avg_voltage": rng.normal(232, 4, len(ts)), "avg_current": kw * 1000 / 230,
                           "voltage_thd": rng.gamma(2, 1.5, len(ts)),
                           "meter_temperature": 30 + 4 * np.sin((h / 24 - .35) * 2 * np.pi)})
        if i == 0:   # missing block of 3 hours
            df = df.drop(df.index[500:512])
        if i == 1:   # register reset mid-way
            df.loc[df.index[3000]:, "cumulative_kwh"] -= df.loc[df.index[3000], "cumulative_kwh"] - 5
        if i == 2:   # spike
            df.loc[df.index[800], "cumulative_kwh"] += 40
            df.loc[df.index[801]:, "cumulative_kwh"] += 40
        if i == 3:   # exact duplicates + a conflicting duplicate
            df = pd.concat([df, df.iloc[100:104], df.iloc[[200]].assign(cumulative_kwh=lambda d: d.cumulative_kwh + 3)])
        if i == 4:   # a decreasing reading (negative interval)
            df.loc[df.index[900], "cumulative_kwh"] -= 2
        rows.append(df)
    ls = pd.concat(rows).sample(frac=1, random_state=seed)   # unsorted, like real exports
    ls["reading_datetime"] = ls["reading_datetime"].dt.strftime("%d-%m-%Y %H:%M")
    ls.to_csv(out / "meter_load_survey.csv", index=False)

    # midnight register reads (true cumulative, before injected errors)
    reg = []
    for i, m in enumerate(meters):
        sub = rows[i].drop_duplicates("reading_datetime").set_index("reading_datetime")["cumulative_kwh"]
        mid = sub[sub.index.hour.isin([0]) & (sub.index.minute == 0)]
        reg.append(pd.DataFrame({"meter_no": m, "read_time": mid.index, "cumulative_kwh": mid.values}))
    reg = pd.concat(reg)
    # one meter's register disagrees on a few days
    sel = (reg.meter_no == meters[6]) & (reg.read_time.between("2026-07-10", "2026-07-13"))
    reg.loc[sel, "cumulative_kwh"] += np.arange(sel.sum()) * 3
    reg.to_csv(out / "meter_registers.csv", index=False)

    k = 150
    st = pd.Timestamp(days[0]) + pd.to_timedelta(rng.integers(0, 100 * 24 * 60, k), unit="min")
    codes = rng.choice(["VOLTAGE_LOW", "COVER_OPEN", "OVERLOAD", "CURRENT_UNBALANCE"], k)
    pd.DataFrame({"meter_no": rng.choice(meters, k), "event_datetime": st,
                  "end_time": st + pd.to_timedelta(rng.integers(5, 300, k), unit="min"),
                  "event_code": codes}).to_csv(out / "meter_events.csv", index=False)
    pf = 60
    st = pd.Timestamp(days[0]) + pd.to_timedelta(rng.integers(0, 100 * 24 * 60, pf), unit="min")
    pd.DataFrame({"meter_no": rng.choice(meters, pf), "outage_start": st,
                  "outage_end": st + pd.to_timedelta(rng.integers(1, 180, pf), unit="min")}).to_csv(
        out / "meter_power_fail_events.csv", index=False)
    det = rng.random(n) < .6
    pd.DataFrame({"meter_no": np.array(meters)[det], "tariff_category": rng.choice(["LT-1A", "LT-2"], det.sum()),
                  "sanctioned_load_kw": rng.choice([1, 2, 3, 5], det.sum()), "section_name": "S-01",
                  "division_name": "D-01", "dtr_name": [f"DT-{x}" for x in rng.integers(1, 5, det.sum())],
                  "feeder": "F-1", "install_date": "2023-03-15"}).to_csv(out / "consumer_details.csv", index=False)
    months = pd.period_range(days[0], days[1], freq="M").astype(str)
    pd.DataFrame([{"meter_no": m, "bill_month": mo, "billed_units": round(rng.uniform(50, 400)), "bill_amount": 0}
                  for m in meters for mo in months]).to_csv(out / "consumer_billing.csv", index=False)
    print(f"Fake raw data for {n} meters written to {out}/")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/")
    ap.add_argument("--meters", type=int, default=40)
    a = ap.parse_args()
    make(Path(a.out), a.meters)
