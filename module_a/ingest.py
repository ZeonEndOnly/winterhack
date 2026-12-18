"""Load raw tables from data/ and rename columns using raw_columns.yaml. The only code that reads raw data."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-]+", "", str(s).lower())


def load_mapping(path: Path | None = None) -> dict:
    with open(path or HERE / "raw_columns.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def find_file(data_dir: Path, stem: str) -> Path | None:
    for ext in (".parquet", ".csv", ".csv.gz", ".xlsx"):
        p = data_dir / f"{stem}{ext}"
        if p.exists():
            return p
    hits = sorted(data_dir.glob(f"{stem}*"))
    return hits[0] if hits else None


def read_any(p: Path, usecols=None) -> pd.DataFrame:
    if p.suffix == ".parquet":
        return pd.read_parquet(p)
    if p.suffix == ".xlsx":
        return pd.read_excel(p)
    return pd.read_csv(p, low_memory=False)


def standardise(df: pd.DataFrame, aliases: dict[str, list[str]]) -> pd.DataFrame:
    lookup = {_norm(c): c for c in df.columns}
    rename = {}
    for target, names in aliases.items():
        for n in names:
            if _norm(n) in lookup and lookup[_norm(n)] not in rename:
                rename[lookup[_norm(n)]] = target
                break
    out = df.rename(columns=rename)
    keep = [c for c in aliases if c in out.columns]
    return out[keep].copy()


def parse_dt(s: pd.Series) -> pd.Series:
    if pd.api.types.is_datetime64_any_dtype(s):
        out = s
    else:
        out = pd.to_datetime(s, errors="coerce", dayfirst=False, format="ISO8601")
        if out.isna().mean() > 0.5:
            out = pd.to_datetime(s, errors="coerce", dayfirst=True)
    if getattr(out.dt, "tz", None) is not None:
        out = out.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    return out


def load_table(data_dir: Path, key: str, mapping: dict | None = None) -> pd.DataFrame | None:
    mapping = mapping or load_mapping()
    p = find_file(Path(data_dir), mapping["files"][key])
    if p is None:
        return None
    df = standardise(read_any(p), mapping["columns"][key])
    if "meter_id" in df:
        df["meter_id"] = df["meter_id"].astype(str).str.strip()
    for c in ("ts", "event_start", "event_end", "installation_date"):
        if c in df:
            df[c] = parse_dt(df[c])
    return df


def load_all(data_dir: Path) -> dict[str, pd.DataFrame | None]:
    m = load_mapping()
    return {k: load_table(data_dir, k, m) for k in m["files"]}
