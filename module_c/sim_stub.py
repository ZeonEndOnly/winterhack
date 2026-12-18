"""Stand-in for module_b.simulator.simulate with the same signature. Used only if Module B is absent."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from contracts.windows import window_slots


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


def simulate(curve, peak_window, dest_window, shift_pct, participation=1.0, interval_minutes=15):
    spd = 24 * 60 // interval_minutes
    kw = curve.set_index("slot")["kw"].reindex(range(spd)).fillna(0).to_numpy(float)
    p, d = window_slots(peak_window, interval_minutes), window_slots(dest_window, interval_minutes)
    moved = kw[p] * shift_pct / 100 * participation
    new = kw.copy()
    new[p] -= moved
    new[d] += moved.sum() / len(d)
    s = np.arange(spd)
    red = kw.max() - new.max()
    return SimResult(pd.DataFrame({"slot": s, "kw": kw}), pd.DataFrame({"slot": s, "kw": new}), kw.max(), new.max(),
                     red, 100 * red / kw.max() if kw.max() else 0, moved.sum() * interval_minutes / 60,
                     kw.max() / kw.mean(), new.max() / new.mean(), ["Scenario estimate, not verified savings", "STUB simulator"])
