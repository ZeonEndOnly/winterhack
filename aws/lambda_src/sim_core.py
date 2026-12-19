"""Pure-Python twin of module_b.simulator.simulate for the Lambda (no pandas/numpy).

Same rules: energy conserved, energy only lands in the destination window, caveat always present.
tests/test_parity.py checks it against module_b.simulator on many inputs.
"""
from __future__ import annotations

CAVEAT = "Scenario estimate, not verified savings"


def _slot(s: str, iv: int) -> int:
    h, m = map(int, s.split(":"))
    return (h * 60 + m) // iv


def window_slots(w, iv: int = 15) -> list[int]:
    spd = 24 * 60 // iv
    a, b = _slot(w[0], iv), _slot(w[1], iv)
    return list(range(a, b)) if b > a else list(range(a, spd)) + list(range(0, b))


def simulate(kw: list, peak_window, dest_window, shift_pct: float, participation: float = 1.0, iv: int = 15) -> dict:
    if not 0 <= shift_pct <= 100 or not 0 <= participation <= 1:
        raise ValueError("shift_pct must be 0-100 and participation 0-1")
    spd = 24 * 60 // iv
    caveats = [CAVEAT]
    base = [(0.0 if v is None else float(v)) for v in (list(kw) + [None] * spd)[:spd]]
    n_missing = sum(1 for v in (list(kw) + [None] * spd)[:spd] if v is None)
    if n_missing:
        caveats.append(f"{n_missing} of {spd} slots had no data and were treated as 0 kW for the scenario")
    dest = window_slots(dest_window, iv)
    peak = window_slots(peak_window, iv)
    overlap = set(peak) & set(dest)
    if overlap:
        caveats.append("Peak and destination windows overlap; overlapping slots are not shifted")
        peak = [s for s in peak if s not in overlap]
    frac = shift_pct / 100 * participation
    moved = {s: base[s] * frac for s in peak}
    new = base[:]
    for s, m in moved.items():
        new[s] -= m
    total = sum(moved.values())
    if dest:
        for s in dest:
            new[s] += total / len(dest)
    if dest and frac > 0 and max(range(spd), key=lambda i: new[i]) in set(dest):
        caveats.append("Shift is large enough to move the peak into the destination window")
    if participation < 1:
        caveats.append(f"Assumes {participation:.0%} of the group takes part")
    caveats.append("Assumes shifted use moves evenly across the destination window")
    par = lambda a: (max(a) / (sum(a) / len(a))) if sum(a) > 0 else None  # noqa: E731
    bp, sp = max(base), max(new)
    return {"baseline": base, "scenario": new, "baseline_peak_kw": bp, "scenario_peak_kw": sp,
            "peak_reduction_kw": bp - sp, "peak_reduction_pct": 100 * (bp - sp) / bp if bp > 0 else 0.0,
            "energy_shifted_kwh": total * iv / 60, "par_before": par(base), "par_after": par(new), "caveats": caveats}


def system_effect(all_kw: list, seg_result: dict) -> dict:
    """Apply one segment's shift to the whole-system curve."""
    base = [(0.0 if v is None else float(v)) for v in all_kw]
    delta = [s - b for s, b in zip(seg_result["scenario"], seg_result["baseline"])]
    new = [b + d for b, d in zip(base, delta)]
    bp, np_ = max(base), max(new)
    return {"system_baseline": base, "system_scenario": new, "system_peak_kw": bp, "system_peak_after_kw": np_,
            "system_peak_cut_kw": bp - np_, "system_peak_cut_pct": 100 * (bp - np_) / bp if bp else 0.0}
