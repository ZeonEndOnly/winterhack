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
