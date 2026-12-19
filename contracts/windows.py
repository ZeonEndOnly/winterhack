"""Small shared helpers for "HH:MM" windows and slots. Pure functions, no I/O."""
from __future__ import annotations

import numpy as np


def hhmm_to_slot(s: str, interval_minutes: int = 15) -> int:
    h, m = map(int, s.split(":"))
    return (h * 60 + m) // interval_minutes


def slot_to_hhmm(slot: int, interval_minutes: int = 15) -> str:
    spd = 24 * 60 // interval_minutes
    mins = (int(slot) % spd) * interval_minutes
    return f"{mins // 60:02d}:{mins % 60:02d}"


def window_slots(window, interval_minutes: int = 15) -> np.ndarray:
    """Slots covered by ("HH:MM", "HH:MM"); end is exclusive; wraps midnight if end <= start."""
    spd = 24 * 60 // interval_minutes
    a, b = hhmm_to_slot(window[0], interval_minutes), hhmm_to_slot(window[1], interval_minutes)
    if b > a:
        return np.arange(a, b)
    return np.r_[np.arange(a, spd), np.arange(0, b)]


def overlaps(a, b, interval_minutes: int = 15) -> bool:
    return bool(np.intersect1d(window_slots(a, interval_minutes), window_slots(b, interval_minutes)).size)


def pick_destination(curve_kw, peak, destinations, interval_minutes: int = 15):
    """The allowed destination that does not touch the peak and has the lowest average load on `curve_kw`
    (system kW by slot). Falls back to the first allowed destination."""
    kw = np.asarray(curve_kw, dtype=float)
    ok = [tuple(d) for d in destinations if not overlaps(d, peak, interval_minutes)]
    if not ok:
        return tuple(destinations[0])
    return min(ok, key=lambda d: float(np.nanmean(kw[window_slots(d, interval_minutes)])))


def active_windows(manifest: dict | None, cfg: dict) -> tuple[tuple[str, str], tuple[str, str]]:
    """Peak and destination windows the pipeline actually used (written by Module B into the manifest);
    the config values are only a fallback for older artifacts."""
    m = manifest or {}
    peak = tuple(m.get("peak_window") or cfg["windows"]["peak"])
    dest = tuple(m.get("dest_window") or cfg["windows"]["offpeak_destinations"][0])
    return peak, dest
