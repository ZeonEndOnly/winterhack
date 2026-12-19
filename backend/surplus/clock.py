"""One place for time. Everything is stored as timezone-aware ISO strings in IST."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def now() -> datetime:
    """Current time in IST. SURPLUS_FAKE_NOW (ISO) freezes it for demos and tests."""
    fake = os.environ.get("SURPLUS_FAKE_NOW")
    return parse(fake) if fake else datetime.now(IST)


def parse(s: str | datetime) -> datetime:
    dt = s if isinstance(s, datetime) else datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt.astimezone(IST)


def iso(dt: datetime) -> str:
    return parse(dt).isoformat(timespec="seconds")


def hhmm(dt: datetime) -> str:
    return parse(dt).strftime("%I:%M %p").lstrip("0")
