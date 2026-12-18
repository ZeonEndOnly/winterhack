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
