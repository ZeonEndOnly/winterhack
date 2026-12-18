"""The single data-access layer for the dashboard. One function per artifact.

Every loader returns None when its file is missing or unreadable, so pages can show
"not available yet" instead of crashing. The artifacts folder defaults to <repo>/artifacts
and can be changed with the GRID_DNA_ARTIFACTS environment variable.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from contracts.schemas import load_config  # noqa: E402


def artifacts_dir() -> Path:
    return Path(os.environ.get("GRID_DNA_ARTIFACTS", ROOT / "artifacts"))


def _mtime(name: str) -> float:
    p = artifacts_dir() / name
    return p.stat().st_mtime if p.exists() else 0.0


@st.cache_data(show_spinner=False)
def _read_parquet(name: str, _mtime_key: float, columns: tuple | None = None) -> pd.DataFrame | None:
    p = artifacts_dir() / name
    if not p.exists():
        return None
    try:
        return pd.read_parquet(p, columns=list(columns) if columns else None)
    except Exception:  # noqa: BLE001
        return None


@st.cache_data(show_spinner=False)
def _read_json(name: str, _mtime_key: float):
    p = artifacts_dir() / name
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _pq(name, columns=None):
    return _read_parquet(name, _mtime(name), tuple(columns) if columns else None)


def _js(name):
    return _read_json(name, _mtime(name))


# ---- config + manifest ----
def config() -> dict:
    return load_config()


def manifest() -> dict | None:
    return _js("manifest.json")


# ---- Module A ----
def load_interval_clean(columns=None):
    return _pq("a_interval_clean.parquet", columns)


def load_meter_meta():
    return _pq("a_meter_meta.parquet")


def load_events_clean():
    return _pq("a_events_clean.parquet")


def load_meter_features():
    return _pq("a_meter_features.parquet")


def load_segments():
    return _pq("a_segments.parquet")


def load_segment_profiles():
    return _pq("a_segment_profiles.parquet")


def load_segment_summary():
    return _js("a_segment_summary.json")


def load_data_quality():
    return _js("a_data_quality.json")


# ---- Module B ----
def load_group_curve():
    return _pq("b_group_curve.parquet")


def load_peak_windows():
    return _js("b_peak_windows.json")


def load_pcs():
    return _pq("b_pcs.parquet")


def load_prps():
    return _pq("b_prps.parquet")


def load_prps_weights():
    return _js("b_prps_weights.json")


def load_anomalies():
    return _pq("b_anomalies.parquet")


def load_sensitivity():
    return _pq("b_sensitivity.parquet")


def load_recommendations():
    return _js("b_recommendations.json")


# ---- the live function ----
def get_simulate():
    """Module B's real simulate() when present, otherwise the stub with the same signature."""
    try:
        from module_b.simulator import simulate
        return simulate, "module_b.simulator"
    except Exception:  # noqa: BLE001
        from module_c.sim_stub import simulate
        return simulate, "module_c.sim_stub"
