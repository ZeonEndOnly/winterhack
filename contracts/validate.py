"""Check a folder of artifacts against contracts/schemas.py.

Usage:
    python contracts/validate.py artifacts/            # all files
    python contracts/validate.py artifacts/ --only a   # only a_* files
    python contracts/validate.py artifacts/ --only b
Exits 0 when every checked file passes, 1 otherwise.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from contracts import schemas as S  # noqa: E402

HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _dtype_ok(series: pd.Series, tag: str) -> bool:
    s = series.dropna()
    if s.empty:
        return True
    if tag == "str":
        return pd.api.types.is_string_dtype(series) or pd.api.types.is_object_dtype(series) and s.map(lambda v: isinstance(v, str)).all()
    if tag == "float":
        return pd.api.types.is_float_dtype(series) or pd.api.types.is_integer_dtype(series)
    if tag == "int":
        return pd.api.types.is_integer_dtype(series) or (pd.api.types.is_float_dtype(series) and (s == s.round()).all())
    if tag == "bool":
        return pd.api.types.is_bool_dtype(series) or s.map(lambda v: isinstance(v, bool)).all()
    if tag == "datetime":
        return pd.api.types.is_datetime64_any_dtype(series)
    if tag == "date":
        return pd.api.types.is_datetime64_any_dtype(series) or s.map(lambda v: hasattr(v, "year")).all()
    return False


def check_parquet(path: Path, name: str) -> list[str]:
    errs: list[str] = []
    df = pd.read_parquet(path)
    schema = S.PARQUET_SCHEMAS[name]
    missing = [c for c in schema if c not in df.columns]
    if missing:
        errs.append(f"missing columns {missing}")
    for col, tag in schema.items():
        if col in df.columns and not _dtype_ok(df[col], tag):
            errs.append(f"column '{col}' should be {tag}, got {df[col].dtype}")
    for col in S.NOT_NULL.get(name, []):
        if col in df.columns and df[col].isna().any():
            errs.append(f"column '{col}' has nulls")
    for (fname, col), allowed in S.ALLOWED_VALUES.items():
        if fname == name and col in df.columns:
            bad = set(df[col].dropna().unique()) - allowed
            if bad:
                errs.append(f"column '{col}' has values outside {sorted(map(str, allowed))}: {sorted(map(str, bad))[:5]}")
    for col in S.RANGE_0_1.get(name, []):
        if col in df.columns:
            s = df[col].dropna()
            if ((s < 0) | (s > 1)).any():
                errs.append(f"column '{col}' outside 0-1")
    if "slot" in df.columns:
        spd = S.load_config()["slots_per_day"]
        s = df["slot"].dropna()
        if ((s < 0) | (s >= spd)).any():
            errs.append(f"slot outside 0..{spd - 1}")
    if name == "b_pcs.parquet" and {"level", "pcs_pct"} <= set(df.columns):
        seg = df.loc[df["level"] == "segment", "pcs_pct"].sum()
        if seg and abs(seg - 100) > 0.5:
            errs.append(f"segment pcs_pct sums to {seg:.2f}, expected 100")
    return errs


def check_json(path: Path, name: str) -> list[str]:
    errs: list[str] = []
    spec = S.JSON_SCHEMAS[name]
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data if spec["type"] == "list" else [data]
    if spec["type"] == "list" and not isinstance(data, list):
        return ["expected a JSON list"]
    if spec["type"] == "dict" and not isinstance(data, dict):
        return ["expected a JSON object"]
    for i, item in enumerate(items):
        miss = [k for k in spec["keys"] if k not in item]
        if miss:
            errs.append(f"item {i} missing keys {miss}")
    if name == "b_peak_windows.json":
        for i, it in enumerate(items):
            for k in ("peak_start", "peak_end"):
                if k in it and not HHMM.match(str(it[k])):
                    errs.append(f"item {i} {k}='{it[k]}' is not HH:MM")
    if name == "b_recommendations.json":
        for i, it in enumerate(items):
            if it.get("confidence") not in {"low", "medium", "high"}:
                errs.append(f"item {i} confidence must be low/medium/high")
            eff = it.get("estimated_effect", {})
            if not isinstance(eff, dict) or not {"peak_kw", "shifted_kwh", "inr_or_null"} <= set(eff):
                errs.append(f"item {i} estimated_effect needs peak_kw, shifted_kwh, inr_or_null")
            for k in ("evidence", "assumptions"):
                if not isinstance(it.get(k), list):
                    errs.append(f"item {i} {k} must be a list")
    return errs


def check_manifest(folder: Path) -> list[str]:
    p = folder / "manifest.json"
    if not p.exists():
        return ["manifest.json missing"]
    m = json.loads(p.read_text(encoding="utf-8"))
    errs = [f"manifest missing '{k}'" for k in S.MANIFEST_KEYS if k not in m]
    cv = S.load_config()["contract_version"]
    if m.get("contract_version") != cv:
        errs.append(f"manifest contract_version {m.get('contract_version')} != config {cv}")
    if m.get("producer") not in {"A", "B", "mock"}:
        errs.append("manifest producer must be A, B or mock")
    return errs


def validate(folder: Path, only: str | None = None) -> dict[str, list[str]]:
    files = S.A_FILES if only == "a" else S.B_FILES if only == "b" else S.A_FILES + S.B_FILES
    results: dict[str, list[str]] = {"manifest.json": check_manifest(folder)}
    for name in files:
        p = folder / name
        if not p.exists():
            results[name] = ["file missing"]
            continue
        try:
            results[name] = check_parquet(p, name) if name.endswith(".parquet") else check_json(p, name)
        except Exception as e:  # noqa: BLE001
            results[name] = [f"could not read: {e}"]
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?", default="artifacts/")
    ap.add_argument("--only", choices=["a", "b"])
    args = ap.parse_args()
    results = validate(Path(args.folder), args.only)
    failed = 0
    for name, errs in results.items():
        if errs:
            failed += 1
            print(f"FAIL {name}")
            for e in errs:
                print(f"     - {e}")
        else:
            print(f"ok   {name}")
    print(f"\n{len(results) - failed}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
