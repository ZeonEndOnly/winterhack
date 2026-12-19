"""Turn the artifacts folder into api_bundle.json: everything the Lambda API needs, as plain JSON.

The Lambda stays dependency-free (no pandas): code computes the facts here, offline.
Usage: python aws/export_bundle.py [--artifacts artifacts/] [--out artifacts/api_bundle.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brief.facts import build_facts  # noqa: E402
from contracts.schemas import load_config  # noqa: E402


def _windows(art: Path, cfg: dict) -> dict:
    """Config windows, with the peak and first destination replaced by the ones the pipeline actually used."""
    from contracts.windows import active_windows
    man = json.loads((art / "manifest.json").read_text())
    peak, dest = active_windows(man, cfg)
    others = [d for d in cfg["windows"]["offpeak_destinations"] if tuple(d) != dest]
    return {**cfg["windows"], "peak": list(peak), "offpeak_destinations": [list(dest)] + others}


def build(art: Path) -> dict:
    import pandas as pd
    cfg = load_config()
    curve = pd.read_parquet(art / "b_group_curve.parquet")
    spd = cfg["slots_per_day"]
    curves: dict = {}
    for (g, d), c in curve.groupby(["group", "day_type"]):
        kw = c.set_index("slot")["kw"].reindex(range(spd))
        curves.setdefault(g, {})[d] = [None if pd.isna(v) else round(float(v), 4) for v in kw]
    summ = json.loads((art / "a_segment_summary.json").read_text())
    return {
        "facts": build_facts(art),
        "curves": curves,
        "labels": {f"seg_{s['segment_id']}": s["segment_label"] for s in summ} | {"all": "All meters"},
        "peak_windows": json.loads((art / "b_peak_windows.json").read_text()),
        "windows": _windows(art, cfg),
        "interval_minutes": cfg["interval_minutes"],
        "recommendations": json.loads((art / "b_recommendations.json").read_text()),
        "manifest": json.loads((art / "manifest.json").read_text()),
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifacts", default=str(ROOT / "artifacts"))
    ap.add_argument("--out")
    a = ap.parse_args()
    art = Path(a.artifacts)
    out = Path(a.out) if a.out else art / "api_bundle.json"
    out.write_text(json.dumps(build(art), ensure_ascii=False))
    print(f"Wrote {out} ({out.stat().st_size / 1024:.0f} KB)")
