"""Peak Relief Simulator: the one live function in the contract (WORK_SPLIT.md 2.4).

Pure function, no file I/O. Moves `shift_pct` of the energy in the peak window,
scaled by `participation`, into the destination window, spread evenly per slot.
Energy is conserved exactly; energy only lands inside the destination window.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from contracts.windows import window_slots

CAVEAT = "Scenario estimate, not verified savings"


@dataclass
class SimResult:
    baseline: pd.DataFrame
    scenario: pd.DataFrame
    baseline_peak_kw: float
    scenario_peak_kw: float
    peak_reduction_kw: float
    peak_reduction_pct: float
    energy_shifted_kwh: float
    par_before: float
    par_after: float
    caveats: list[str] = field(default_factory=list)


def simulate(
    curve: pd.DataFrame,
    peak_window: tuple[str, str],
    dest_window: tuple[str, str],
    shift_pct: float,
    participation: float = 1.0,
    interval_minutes: int = 15,
) -> SimResult:
    if not 0 <= shift_pct <= 100:
        raise ValueError("shift_pct must be between 0 and 100")
    if not 0 <= participation <= 1:
        raise ValueError("participation must be between 0 and 1")
    spd = 24 * 60 // interval_minutes
    caveats = [CAVEAT]

    base = (curve[["slot", "kw"]].groupby("slot", as_index=True)["kw"].sum(min_count=1)
            .reindex(range(spd)))
    n_missing = int(base.isna().sum())
    if n_missing:
        caveats.append(f"{n_missing} of {spd} slots had no data and were treated as 0 kW for the scenario")
    kw = base.fillna(0.0).to_numpy(dtype=float)

    peak = window_slots(peak_window, interval_minutes)
    dest = window_slots(dest_window, interval_minutes)
    overlap = np.intersect1d(peak, dest)
    if overlap.size:
        caveats.append("Peak and destination windows overlap; overlapping slots are not shifted")
        peak = np.setdiff1d(peak, overlap)

    frac = shift_pct / 100.0 * participation
    moved = kw[peak] * frac
    new = kw.copy()
    new[peak] -= moved
    if dest.size:
        new[dest] += moved.sum() / dest.size
    hours = interval_minutes / 60.0
    shifted_kwh = float(moved.sum() * hours)

    def par(a: np.ndarray) -> float:
        m = a.mean()
        return float(a.max() / m) if m > 0 else float("nan")

    b_peak, s_peak = float(kw.max()), float(new.max())
    red = b_peak - s_peak
    if dest.size and frac > 0 and int(new.argmax()) in set(dest.tolist()):
        caveats.append("Shift is large enough to move the peak into the destination window")
    if participation < 1:
        caveats.append(f"Assumes {participation:.0%} of the group takes part")
    caveats.append("Assumes shifted use moves evenly across the destination window")

    slots = np.arange(spd)
    return SimResult(
        baseline=pd.DataFrame({"slot": slots, "kw": kw}),
        scenario=pd.DataFrame({"slot": slots, "kw": new}),
        baseline_peak_kw=b_peak,
        scenario_peak_kw=s_peak,
        peak_reduction_kw=float(red),
        peak_reduction_pct=float(100 * red / b_peak) if b_peak > 0 else 0.0,
        energy_shifted_kwh=shifted_kwh,
        par_before=par(kw),
        par_after=par(new),
        caveats=caveats,
    )
