# Interface contract (v1.0)

Copied from WORK_SPLIT.md Section 2. Change only by agreement: edit contracts/ and make_mock_artifacts.py together and bump contract_version.


### 2.1 Shared conventions (`contracts/config.yaml`)

```yaml
contract_version: "1.0"
timezone: "Asia/Kolkata"        # all timestamps tz-naive local time
interval_minutes: 15            # A confirms from data; resamples if different
slots_per_day: 96               # 24*60/interval_minutes
windows:                        # initial defaults; B may propose updates after peak analysis
  peak:    ["18:00", "22:00"]
  evening: ["18:00", "23:00"]
  night:   ["23:00", "05:00"]   # wraps midnight
  offpeak_destinations:         # allowed targets for the simulator
    - ["10:00", "16:00"]
    - ["23:00", "05:00"]
splits:
  train: ["2025-09-01", "2026-07-31"]
  val:   ["2026-08-01", "2026-09-30"]
  test:  ["2026-10-01", "2026-10-31"]
paths:
  artifacts: "artifacts/"
```

Rules:
* `meter_id` is always the masked string ID as given. Never re-identify.
* `slot` = interval index within the day, 0 to `slots_per_day - 1` (slot 72 = 18:00 for 15-min data).
* `day_type` is `"weekday"` or `"weekend"`.
* Missing values are `NaN`/null, never 0.
* Power in kW, energy in kWh, money in INR.
* Window strings are `"HH:MM"`; a window whose end is earlier than its start wraps midnight.
* Every artifact folder contains `manifest.json`: `{"contract_version", "created_at", "producer": "A"|"B"|"mock", "source_split": [...], "interval_minutes"}`.

### 2.2 Files produced by Module A (`artifacts/a_*`)

| File | Grain | Columns (dtype) |
|---|---|---|
| `a_interval_clean.parquet` | meter × interval | `meter_id` str, `ts` datetime (interval start), `kwh` float, `avg_kw` float, `voltage` float, `current` float, `thd` float, `temperature` float, `dq_flag` str (`ok`, `missing`, `negative`, `spike`, `duplicate`, `register_mismatch`), `split` str (`train`/`val`/`test`) |
| `a_meter_meta.parquet` | meter | `meter_id` str, `has_details` bool, `tariff` str, `contract_load_kw` float, `section` str, `division` str, `transformer_name` str, `feeder_name` str, `installation_date` date (all nullable except first two) |
| `a_events_clean.parquet` | event | `meter_id` str, `event_start` datetime, `event_end` datetime (nullable), `event_type` str, `event_category` str, `is_power_fail` bool |
| `a_meter_features.parquet` | meter × window | `meter_id` str, `window` str (`"2025-09"` monthly or `"train"`/`"val"`), `avg_kw`, `peak_kw`, `par`, `load_factor`, `peak_share`, `night_ratio`, `evening_share`, `cv`, `weekend_diff`, `voltage_iqr`, `current_iqr`, `thd_median`, `temp_median`, `event_rate` (all float), `coverage` float 0–1, `n_valid_days` int |
| `a_segments.parquet` | meter × window | `meter_id` str, `window` str, `segment_id` int, `segment_label` str, `dist_to_centroid` float, `assign_confidence` float 0–1 |
| `a_segment_profiles.parquet` | segment × day_type × slot | `segment_id` int, `segment_label` str, `day_type` str, `slot` int, `mean_kw` float, `p25_kw` float, `p75_kw` float, `total_kw` float (sum over meters in segment), `n_meters` int |
| `a_segment_summary.json` | segment | list of `{segment_id, segment_label, description, n_meters, key_features: {name: value}, silhouette}` |
| `a_data_quality.json` | dataset | `{rows, meters, date_range, missing_pct, duplicate_pct, flag_counts: {...}, meters_with_details, meters_with_load_survey}` |

Feature definitions follow Section 5 and Appendix B of the guide (e.g. `par = peak_kw / avg_kw`, `load_factor = avg_kw / peak_kw`, `peak_share = energy in config peak window / total energy`).

### 2.3 Files produced by Module B (`artifacts/b_*`)

| File | Grain | Columns / fields |
|---|---|---|
| `b_group_curve.parquet` | group × day_type × slot | `group` str (`"all"` or `"seg_<id>"`), `day_type` str, `slot` int, `kw` float |
| `b_peak_windows.json` | group | list of `{group, day_type, peak_start "HH:MM", peak_end "HH:MM", peak_kw, avg_kw, par}` |
| `b_pcs.parquet` | meter or segment | `level` str (`meter`/`segment`), `id` str, `segment_id` int, `peak_kwh` float, `pcs_pct` float |
| `b_prps.parquet` | segment | `segment_id` int, `segment_label` str, `peak_share_n`, `peakiness_n`, `shift_opportunity_n`, `stability_n`, `data_confidence_n` (floats 0–1), `prps` float, `rank` int |
| `b_prps_weights.json` | — | `{w_peak_share, w_peakiness, w_shift_opportunity, w_stability, w_data_confidence, notes}` |
| `b_anomalies.parquet` | flag | `meter_id` str, `date` date, `flag_type` str (`sudden_increase`, `sudden_decrease`, `sustained_night_load`, `missing_block`, `register_inconsistency`, `unusual_profile`), `score` float, `evidence` str, `related_events` int, `status` str (always `"requires review"`) |
| `b_sensitivity.parquet` | segment × shift % | `segment_id` int, `shift_pct` float (5/10/15), `peak_reduction_kw`, `peak_reduction_pct`, `energy_shifted_kwh` |
| `b_recommendations.json` | recommendation | list of `{rec_id, priority, target_segment_id, target_label, evidence: [str], action, estimated_effect: {peak_kw, shifted_kwh, inr_or_null}, confidence: "low"/"medium"/"high", assumptions: [str], data_quality_note}` |

### 2.4 The one live function: `module_b/simulator.py`

C calls this directly so the slider in the dashboard reacts instantly. It is a pure function with no file I/O.

```python
from dataclasses import dataclass
import pandas as pd

@dataclass
class SimResult:
    baseline: pd.DataFrame        # columns: slot, kw
    scenario: pd.DataFrame        # columns: slot, kw
    baseline_peak_kw: float
    scenario_peak_kw: float
    peak_reduction_kw: float
    peak_reduction_pct: float
    energy_shifted_kwh: float
    par_before: float
    par_after: float
    caveats: list[str]

def simulate(
    curve: pd.DataFrame,                 # columns: slot, kw (one day, one group)
    peak_window: tuple[str, str],        # ("18:00", "22:00")
    dest_window: tuple[str, str],        # ("10:00", "16:00")
    shift_pct: float,                    # 0-100, share of peak-window energy moved
    participation: float = 1.0,          # 0-1, share of group assumed to take part
    interval_minutes: int = 15,
) -> SimResult: ...
```

Hard rules: energy is conserved (`sum(baseline kWh) == sum(scenario kWh)` within 1e-6), energy only moves into `dest_window`, and `caveats` always contains "Scenario estimate, not verified savings".

C gets the input curve from `b_group_curve.parquet` (or `a_segment_profiles.parquet` `total_kw`) filtered to one group and day type.

---

