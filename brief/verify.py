"""Check AI-written text against the facts: every number and time in it must come from the facts."""
from __future__ import annotations

import re

TIME = re.compile(r"\b([01]?\d|2[0-3]):[0-5]\d\b")
NUM = re.compile(r"(?<![\w.])\d+(?:,\d{3})*(?:\.\d+)?")
BANNED = re.compile(r"\b(theft|thief|steal\w*|fraud\w*|tamper\w*|fault(y)?|chori|चोरी)\b", re.I)


def _variants(v) -> set[str]:
    out = set()
    if isinstance(v, bool) or v is None:
        return out
    if isinstance(v, (int, float)):
        for d in (0, 1, 2):
            r = round(float(v), d)
            out.add(f"{r:.{d}f}")
            out.add(f"{r:,.{d}f}".replace(",", ""))
        if float(v).is_integer():
            out.add(str(int(v)))
    elif isinstance(v, str):
        out |= {m.replace(",", "") for m in NUM.findall(v)}
    return out


def allowed_numbers(facts: dict) -> tuple[set[str], set[str]]:
    nums, times = set(), set()
    for k, v in facts.items():
        if isinstance(v, str) and TIME.fullmatch(v.strip()):
            h, m = v.split(":")
            times |= {v, f"{int(h)}:{m}"}
            continue
        if isinstance(v, str) and k in ("data_from", "data_to", "built_at"):
            nums |= {p.lstrip("0") or "0" for p in re.split(r"[-T: .]", v) if p.isdigit()}
            nums |= {p for p in re.split(r"[-T: .]", v) if p.isdigit()}
            continue
        nums |= _variants(v)
    return nums, times


def check(text: str, facts: dict) -> list[str]:
    """Return a list of problems; empty means the text only uses facts."""
    problems = []
    nums, times = allowed_numbers(facts)
    for m in TIME.finditer(text):
        if m.group(0) not in times:
            problems.append(f"time {m.group(0)} is not in the facts")
    stripped = TIME.sub(" ", text)
    for m in NUM.finditer(stripped):
        n = m.group(0).replace(",", "")
        if n not in nums:
            problems.append(f"number {m.group(0)} is not in the facts")
    if BANNED.search(text):
        problems.append("text uses an accusatory word")
    return problems
