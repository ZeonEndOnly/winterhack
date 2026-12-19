"""Module A: raw data in data/ -> artifacts/a_*.

Usage: python module_a/run_a.py [--data data/] [--artifacts artifacts/]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from contracts.schemas import load_config  # noqa: E402
from module_a import features, ingest, master_table, quality_checks, segmentation  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--artifacts", default=str(ROOT / "artifacts"))
    a = ap.parse_args()
    t0 = time.time()
    data, art = Path(a.data), Path(a.artifacts)
    art.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    data_source = None
    src = data / "SOURCE.json"           # a public dataset may bring its own date splits (see data_sources/)
    if src.exists():
        s = json.loads(src.read_text())
        data_source = {k: s.get(k) for k in ("source", "doi", "licence", "window", "retrieved_at")}
        if s.get("splits"):
            cfg["splits"] = s["splits"]
            print(f"Using date splits from {src.name}: {cfg['splits']}")

    raw = ingest.load_all(data)
    if raw["load_survey"] is None:
        print(f"ERROR: no meter_load_survey file in {data}/ (see module_a/raw_columns.yaml)")
        return 2
    missing_cols = {"meter_id", "ts", "kwh"} - set(raw["load_survey"].columns)
    if missing_cols:
        print(f"ERROR: load survey lacks {missing_cols}; add the raw names to module_a/raw_columns.yaml")
        return 2

    interval, info = quality_checks.clean_load_survey(raw["load_survey"], raw["registers"], cfg)
    iv = info["interval_minutes"]
    if iv != cfg["interval_minutes"]:
        print(f"WARNING: data interval is {iv} min but config says {cfg['interval_minutes']}. Update contracts/config.yaml.")
    interval.to_parquet(art / "a_interval_clean.parquet", index=False)

    meta = master_table.meter_meta(interval["meter_id"], raw["details"])
    meta.to_parquet(art / "a_meter_meta.parquet", index=False)
    events = master_table.events_clean(raw["events"], raw["power_fail"])
    events.to_parquet(art / "a_events_clean.parquet", index=False)

    feats = features.build(interval, events, cfg, iv)
    feats.to_parquet(art / "a_meter_features.parquet", index=False)

    segs, summary, seg_report = segmentation.run(feats)
    segs.to_parquet(art / "a_segments.parquet", index=False)
    segmentation.profiles(interval, segs, iv).to_parquet(art / "a_segment_profiles.parquet", index=False)
    (art / "a_segment_summary.json").write_text(json.dumps(summary, indent=2))

    fc = interval["dq_flag"].value_counts().to_dict()
    dq = {"rows": int(len(interval)), "meters": int(interval["meter_id"].nunique()),
          "date_range": [str(interval["ts"].min()), str(interval["ts"].max())],
          "missing_pct": round(100 * fc.get("missing", 0) / max(len(interval), 1), 3),
          "duplicate_pct": round(100 * (info["exact_duplicates"] + info["conflicting_duplicates"]) / max(info["rows_in"], 1), 3),
          "flag_counts": {k: int(v) for k, v in fc.items()},
          "meters_with_details": int(meta["has_details"].sum()),
          "meters_with_load_survey": int(interval["meter_id"].nunique()),
          "cleaning": info, "segmentation": seg_report}
    (art / "a_data_quality.json").write_text(json.dumps(dq, indent=2, default=str))

    (art / "manifest.json").write_text(json.dumps({
        "contract_version": cfg["contract_version"], "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "producer": "A", "source_split": sorted(interval["split"].unique().tolist()), "interval_minutes": iv,
        **({"data_source": data_source} if data_source else {})}, indent=2))
    print(f"Module A done in {time.time() - t0:.1f}s: {dq['meters']} meters, {dq['rows']} rows, "
          f"k={seg_report['k']} segments (silhouette {seg_report['silhouette']}), stability {seg_report['train_val_stability']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
