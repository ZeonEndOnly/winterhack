import json

import numpy as np
import pandas as pd
import pytest

from contracts.windows import window_slots
from module_b import peak_intelligence, recommendations
from module_b.anomaly_detection import STATUS, detect
from module_b.simulator import CAVEAT, simulate


def curve_with_peak(start_h=18, end_h=22, spd=96):
    kw = np.full(spd, 1.0)
    kw[start_h * 4:end_h * 4] = 5.0
    return pd.DataFrame({"slot": np.arange(spd), "kw": kw})


@pytest.mark.parametrize("pct,part", [(0, 1), (5, 1), (10, 0.5), (15, 0.3), (100, 1)])
def test_simulate_conserves_energy(pct, part):
    c = curve_with_peak()
    r = simulate(c, ("18:00", "22:00"), ("10:00", "16:00"), pct, part)
    assert abs(r.baseline.kw.sum() - r.scenario.kw.sum()) < 1e-6
    assert CAVEAT in r.caveats


def test_simulate_only_moves_into_dest():
    c = curve_with_peak()
    r = simulate(c, ("18:00", "22:00"), ("10:00", "16:00"), 10)
    diff = r.scenario.kw.to_numpy() - r.baseline.kw.to_numpy()
    dest = set(window_slots(("10:00", "16:00")).tolist())
    peak = set(window_slots(("18:00", "22:00")).tolist())
    for s, d in enumerate(diff):
        if d > 1e-12:
            assert s in dest
        if d < -1e-12:
            assert s in peak
    assert r.peak_reduction_kw == pytest.approx(0.5)
    assert r.energy_shifted_kwh == pytest.approx(0.1 * 5 * 16 * 0.25)
    assert r.par_after < r.par_before


def test_simulate_wrapping_dest_window():
    c = curve_with_peak()
    r = simulate(c, ("18:00", "22:00"), ("23:00", "05:00"), 15)
    assert abs(r.baseline.kw.sum() - r.scenario.kw.sum()) < 1e-6
    assert r.scenario.kw.iloc[0] > 1.0 and r.scenario.kw.iloc[92] > 1.0


def test_simulate_rejects_bad_inputs():
    with pytest.raises(ValueError):
        simulate(curve_with_peak(), ("18:00", "22:00"), ("10:00", "16:00"), 120)


def test_peak_window_found():
    st, en = peak_intelligence.find_peak_window(curve_with_peak().kw.to_numpy(), 4, 15)
    assert (st, en) == (72, 88)


def test_peak_window_wraps_midnight():
    kw = np.ones(96)
    kw[92:] = 5
    kw[:12] = 5
    st, en = peak_intelligence.find_peak_window(kw, 4, 15)
    assert st in range(88, 96) or st < 12


@pytest.fixture(scope="module")
def mock_art(tmp_path_factory):
    from contracts.make_mock_artifacts import make
    out = tmp_path_factory.mktemp("art")
    make(out, 60, 3)
    return out


def test_pcs_sums_to_100(mock_art):
    iv = pd.read_parquet(mock_art / "a_interval_clean.parquet")
    seg = pd.read_parquet(mock_art / "a_segments.parquet")
    p = peak_intelligence.pcs(iv, seg, ("18:00", "22:00"))
    assert p[p.level == "segment"].pcs_pct.sum() == pytest.approx(100)
    assert p[p.level == "meter"].pcs_pct.sum() == pytest.approx(100)


def test_run_b_end_to_end(mock_art, monkeypatch):
    import sys
    from contracts.validate import validate
    from module_b import run_b
    monkeypatch.setattr(sys, "argv", ["run_b", "--artifacts", str(mock_art)])
    assert run_b.main() == 0
    res = validate(mock_art, "b")
    assert all(not e for e in res.values()), res
    prps = pd.read_parquet(mock_art / "b_prps.parquet")
    for c in [c for c in prps.columns if c.endswith("_n")]:
        assert prps[c].between(0, 1).all()
    an = pd.read_parquet(mock_art / "b_anomalies.parquet")
    assert (an.status == STATUS).all()
    assert not an.evidence.str.contains("theft|fault", case=False).any()
    recs = json.loads((mock_art / "b_recommendations.json").read_text())
    req = {"rec_id", "priority", "target_segment_id", "target_label", "evidence", "action",
           "estimated_effect", "confidence", "assumptions", "data_quality_note"}
    assert recs and all(req <= set(r) for r in recs)
