from contracts.make_mock_artifacts import make
from contracts.validate import validate


def test_mock_artifacts_validate(tmp_path):
    make(tmp_path, 40, 1)
    res = validate(tmp_path)
    assert all(not e for e in res.values()), res


def test_validate_catches_missing_and_bad_values(tmp_path):
    import pandas as pd
    make(tmp_path, 40, 1)
    (tmp_path / "b_prps.parquet").unlink()
    an = pd.read_parquet(tmp_path / "b_anomalies.parquet")
    an.loc[0, "status"] = "theft"
    an.to_parquet(tmp_path / "b_anomalies.parquet")
    res = validate(tmp_path)
    assert res["b_prps.parquet"] == ["file missing"]
    assert res["b_anomalies.parquet"]


def test_pick_destination_avoids_peak():
    import numpy as np
    from contracts.windows import pick_destination
    kw = np.ones(96)
    kw[92:] = kw[:20] = 0.5          # quiet night
    assert pick_destination(kw, ("07:45", "11:45"), [["10:00", "16:00"], ["23:00", "05:00"]]) == ("23:00", "05:00")
    assert pick_destination(kw, ("18:00", "22:00"), [["10:00", "16:00"], ["23:00", "05:00"]]) == ("23:00", "05:00")
    assert pick_destination(kw, ("00:00", "06:00"), [["10:00", "16:00"], ["23:00", "05:00"]]) == ("10:00", "16:00")
