"""Column names and dtypes for every artifact in the contract (WORK_SPLIT.md Section 2).

dtype tags: "str", "float", "int", "bool", "datetime", "date".
Nullable columns may contain NaN/None. Non-nullable ones are listed in NOT_NULL.
"""
from pathlib import Path
import yaml

CONTRACT_DIR = Path(__file__).resolve().parent


def load_config() -> dict:
    with open(CONTRACT_DIR / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


FEATURE_COLS = [
    "avg_kw", "peak_kw", "par", "load_factor", "peak_share", "night_ratio",
    "evening_share", "cv", "weekend_diff", "voltage_iqr", "current_iqr",
    "thd_median", "temp_median", "event_rate",
]

PARQUET_SCHEMAS: dict[str, dict[str, str]] = {
    # ---- Module A ----
    "a_interval_clean.parquet": {
        "meter_id": "str", "ts": "datetime", "kwh": "float", "avg_kw": "float",
        "voltage": "float", "current": "float", "thd": "float", "temperature": "float",
        "dq_flag": "str", "split": "str",
    },
    "a_meter_meta.parquet": {
        "meter_id": "str", "has_details": "bool", "tariff": "str", "contract_load_kw": "float",
        "section": "str", "division": "str", "transformer_name": "str", "feeder_name": "str",
        "installation_date": "date",
    },
    "a_events_clean.parquet": {
        "meter_id": "str", "event_start": "datetime", "event_end": "datetime",
        "event_type": "str", "event_category": "str", "is_power_fail": "bool",
    },
    "a_meter_features.parquet": {
        "meter_id": "str", "window": "str",
        **{c: "float" for c in FEATURE_COLS},
        "coverage": "float", "n_valid_days": "int",
    },
    "a_segments.parquet": {
        "meter_id": "str", "window": "str", "segment_id": "int", "segment_label": "str",
        "dist_to_centroid": "float", "assign_confidence": "float",
    },
    "a_segment_profiles.parquet": {
        "segment_id": "int", "segment_label": "str", "day_type": "str", "slot": "int",
        "mean_kw": "float", "p25_kw": "float", "p75_kw": "float", "total_kw": "float",
        "n_meters": "int",
    },
    # ---- Module B ----
    "b_group_curve.parquet": {"group": "str", "day_type": "str", "slot": "int", "kw": "float"},
    "b_pcs.parquet": {
        "level": "str", "id": "str", "segment_id": "int", "peak_kwh": "float", "pcs_pct": "float",
    },
    "b_prps.parquet": {
        "segment_id": "int", "segment_label": "str", "peak_share_n": "float",
        "peakiness_n": "float", "shift_opportunity_n": "float", "stability_n": "float",
        "data_confidence_n": "float", "prps": "float", "rank": "int",
    },
    "b_anomalies.parquet": {
        "meter_id": "str", "date": "date", "flag_type": "str", "score": "float",
        "evidence": "str", "related_events": "int", "status": "str",
    },
    "b_sensitivity.parquet": {
        "segment_id": "int", "shift_pct": "float", "peak_reduction_kw": "float",
        "peak_reduction_pct": "float", "energy_shifted_kwh": "float",
    },
}

NOT_NULL: dict[str, list[str]] = {
    "a_interval_clean.parquet": ["meter_id", "ts", "dq_flag", "split"],
    "a_meter_meta.parquet": ["meter_id", "has_details"],
    "a_events_clean.parquet": ["meter_id", "event_start", "event_type", "is_power_fail"],
    "a_meter_features.parquet": ["meter_id", "window", "coverage", "n_valid_days"],
    "a_segments.parquet": ["meter_id", "window", "segment_id", "segment_label"],
    "a_segment_profiles.parquet": ["segment_id", "day_type", "slot", "n_meters"],
    "b_group_curve.parquet": ["group", "day_type", "slot"],
    "b_pcs.parquet": ["level", "id"],
    "b_prps.parquet": ["segment_id", "prps", "rank"],
    "b_anomalies.parquet": ["meter_id", "date", "flag_type", "status"],
    "b_sensitivity.parquet": ["segment_id", "shift_pct"],
}

ALLOWED_VALUES: dict[tuple[str, str], set] = {
    ("a_interval_clean.parquet", "dq_flag"): {"ok", "missing", "negative", "spike", "duplicate", "register_mismatch"},
    ("a_interval_clean.parquet", "split"): {"train", "val", "test"},
    ("a_segment_profiles.parquet", "day_type"): {"weekday", "weekend"},
    ("b_group_curve.parquet", "day_type"): {"weekday", "weekend"},
    ("b_pcs.parquet", "level"): {"meter", "segment"},
    ("b_anomalies.parquet", "flag_type"): {
        "sudden_increase", "sudden_decrease", "sustained_night_load",
        "missing_block", "register_inconsistency", "unusual_profile",
    },
    ("b_anomalies.parquet", "status"): {"requires review"},
    ("b_sensitivity.parquet", "shift_pct"): {5.0, 10.0, 15.0},
}

RANGE_0_1: dict[str, list[str]] = {
    "a_meter_features.parquet": ["coverage"],
    "a_segments.parquet": ["assign_confidence"],
    "b_prps.parquet": ["peak_share_n", "peakiness_n", "shift_opportunity_n", "stability_n",
                       "data_confidence_n"],
}

JSON_SCHEMAS: dict[str, dict] = {
    "a_segment_summary.json": {
        "type": "list",
        "keys": ["segment_id", "segment_label", "description", "n_meters", "key_features", "silhouette"],
    },
    "a_data_quality.json": {
        "type": "dict",
        "keys": ["rows", "meters", "date_range", "missing_pct", "duplicate_pct", "flag_counts",
                 "meters_with_details", "meters_with_load_survey"],
    },
    "b_peak_windows.json": {
        "type": "list",
        "keys": ["group", "day_type", "peak_start", "peak_end", "peak_kw", "avg_kw", "par"],
    },
    "b_prps_weights.json": {
        "type": "dict",
        "keys": ["w_peak_share", "w_peakiness", "w_shift_opportunity", "w_stability",
                 "w_data_confidence", "notes"],
    },
    "b_recommendations.json": {
        "type": "list",
        "keys": ["rec_id", "priority", "target_segment_id", "target_label", "evidence", "action",
                 "estimated_effect", "confidence", "assumptions", "data_quality_note"],
    },
}

MANIFEST_KEYS = ["contract_version", "created_at", "producer", "source_split", "interval_minutes"]

A_FILES = [f for f in list(PARQUET_SCHEMAS) + list(JSON_SCHEMAS) if f.startswith("a_")]
B_FILES = [f for f in list(PARQUET_SCHEMAS) + list(JSON_SCHEMAS) if f.startswith("b_")]
