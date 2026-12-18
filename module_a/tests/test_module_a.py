import numpy as np
import pandas as pd
import pytest

from contracts.schemas import load_config
from module_a import master_table, quality_checks as qc


def raw(n=96 * 2, cum=True, meter="M1"):
    ts = pd.date_range("2026-07-01", periods=n, freq="15min")
    kwh = np.full(n, 0.25)
    return pd.DataFrame({"meter_id": meter, "ts": ts, "kwh": 100 + np.cumsum(kwh) if cum else kwh})


def test_exact_duplicate_collapsed_conflict_flagged():
    d = raw(cum=False)
    d = pd.concat([d, d.iloc[[5]], d.iloc[[10]].assign(kwh=9.0)])
    out, info = qc.clean_load_survey(d, None, load_config())
    assert info["exact_duplicates"] == 1 and info["conflicting_duplicates"] == 1
    assert (out["dq_flag"] == "duplicate").sum() == 1
    assert out.duplicated(["meter_id", "ts"]).sum() == 0


def test_missing_block_kept_as_nan_not_zero():
    d = raw().drop(index=range(20, 26))
    out, _ = qc.clean_load_survey(d, None, load_config())
    m = out[out["dq_flag"] == "missing"]
    assert len(m) >= 6 and m["kwh"].isna().all()
    assert (out["kwh"] == 0).sum() == 0


def test_register_reset_not_negative():
    d = raw()
    d.loc[100:, "kwh"] = d.loc[100:, "kwh"] - d.loc[100, "kwh"] + 0.3
    out, info = qc.clean_load_survey(d, None, load_config())
    assert info["energy_is_cumulative"] and info["register_resets"] == 1
    assert (out["dq_flag"] == "negative").sum() == 0


def test_negative_interval_flagged():
    d = raw(cum=False)
    d.loc[30, "kwh"] = -0.4
    out, _ = qc.clean_load_survey(d, None, load_config())
    assert (out["dq_flag"] == "negative").sum() == 1
    assert out.loc[out["dq_flag"] == "negative", "kwh"].iloc[0] == pytest.approx(-0.4)


def test_spike_flagged():
    d = raw(cum=False)
    d["kwh"] = d["kwh"] * np.random.default_rng(0).uniform(0.8, 1.2, len(d))
    d.loc[40, "kwh"] = 50
    out, _ = qc.clean_load_survey(d, None, load_config())
    assert out.loc[out["dq_flag"] == "spike", "kwh"].tolist() == [50]


def test_register_mismatch_flags_day():
    d = raw(n=96 * 3)
    reg = pd.DataFrame({"meter_id": "M1", "ts": pd.to_datetime(["2026-07-01", "2026-07-02", "2026-07-03"]),
                        "kwh_register": [100.0, 100 + 24 * 1.5, 100 + 48]})   # day 1 register says 36, intervals say 24
    out, info = qc.clean_load_survey(d, reg, load_config())
    assert info["register_mismatch_days"] == 1
    # day 1 is incomplete (first cumulative diff unknown), so day 2 (register 12 vs intervals 24) is flagged
    day2 = out[out["ts"].dt.date == pd.Timestamp("2026-07-02").date()]
    assert (day2["dq_flag"] == "register_mismatch").sum() == 96


def test_meta_partial_details():
    meta = master_table.meter_meta(pd.Series(["A", "B"]), pd.DataFrame({"meter_id": ["A"], "tariff": ["LT-1"]}))
    assert meta.set_index("meter_id").loc["A", "has_details"] and not meta.set_index("meter_id").loc["B", "has_details"]


def test_events_merge_power_fail():
    ev = pd.DataFrame({"meter_id": ["A"], "event_start": [pd.Timestamp("2026-07-01")], "event_type": ["cover_open"]})
    pf = pd.DataFrame({"meter_id": ["A"], "event_start": [pd.Timestamp("2026-07-02")], "event_end": [pd.Timestamp("2026-07-01")]})
    out = master_table.events_clean(ev, pf)
    assert out["is_power_fail"].sum() == 1 and out["event_end"].isna().all()
    assert set(out["event_category"]) == {"tamper_indication", "supply"}


def test_run_a_end_to_end(tmp_path, monkeypatch):
    import sys
    from contracts.validate import validate
    from module_a import make_fake_raw, run_a
    make_fake_raw.make(tmp_path / "data", n=30, days=("2026-07-01", "2026-08-15"))
    monkeypatch.setattr(sys, "argv", ["run_a", "--data", str(tmp_path / "data"), "--artifacts", str(tmp_path / "art")])
    assert run_a.main() == 0
    res = validate(tmp_path / "art", "a")
    assert all(not e for e in res.values()), res
