"""Photo estimate with Amazon Bedrock (vision). The caterer always confirms or edits before anything is posted.

The model returns dish names, veg/non-veg and a servings range. Code then checks the shape, clamps silly numbers,
and adds the risk class itself. If Bedrock is not configured or fails, the caterer simply types the dishes in.
"""
from __future__ import annotations

import base64
import json
import os
import re

from ..core.rules import looks_nonveg

MODEL_ID = os.environ.get("BEDROCK_VISION_MODEL_ID", "")          # e.g. apac.amazon.nova-lite-v1:0
GUARDRAIL_ID = os.environ.get("GUARDRAIL_ID", "")
GUARDRAIL_VERSION = os.environ.get("GUARDRAIL_VERSION", "DRAFT")
MAX_SERVINGS_PER_DISH = 1500

PROMPT = """You are helping a wedding caterer in India donate leftover food to a night shelter.
Look at the photo of serving vessels. For each distinct dish you can see, estimate:
- name: common Indian name of the dish (e.g. "Veg Biryani", "Dal Tadka", "Butter Naan")
- veg: true if vegetarian, false if it contains meat, fish or egg
- servings_low and servings_high: how many adult plate servings are left (one serving is about 250 g)
- vessel: what it is in (e.g. "large handi", "steel tray")
Return ONLY JSON like {"dishes":[{"name":"...","veg":true,"servings_low":40,"servings_high":60,"vessel":"..."}]}.
If you cannot see food, return {"dishes":[]}. Do not judge whether the food is safe; a separate rule does that."""


def _fmt(media_type: str) -> str:
    return {"image/png": "png", "image/webp": "webp", "image/gif": "gif"}.get(media_type, "jpeg")


def _veg(d: dict, name: str) -> bool | None:
    """True or False only when it is clear; None makes the caterer choose. Meat words always mean non-veg."""
    if looks_nonveg(name):
        return False
    return {"true": True, "false": False}.get(str(d.get("veg")).strip().lower())


def parse_model_json(text: str) -> list[dict]:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    out = []
    for d in data.get("dishes", [])[:12]:
        name = str(d.get("name", "")).strip()[:60]
        if not name:
            continue
        lo = max(0, min(int(float(d.get("servings_low", 0) or 0)), MAX_SERVINGS_PER_DISH))
        hi = max(lo, min(int(float(d.get("servings_high", lo) or lo)), MAX_SERVINGS_PER_DISH))
        out.append({"name": name, "veg": _veg(d, name), "servings_low": lo, "servings_high": hi,
                    "servings": (lo + hi) // 2, "vessel": str(d.get("vessel", ""))[:40]})
    return out


def from_photo(image_b64: str, media_type: str = "image/jpeg") -> dict:
    """Returns {"dishes": [...], "source": ..., "note": ...}. Never raises: falls back to manual entry."""
    if not MODEL_ID:
        return {"dishes": [], "source": "manual", "note": "Photo estimate is off (no Bedrock model configured). "
                                                          "Please type the dishes in."}
    try:
        import boto3
        c = boto3.client("bedrock-runtime")
        kw = {}
        if GUARDRAIL_ID:
            kw["guardrailConfig"] = {"guardrailIdentifier": GUARDRAIL_ID, "guardrailVersion": GUARDRAIL_VERSION}
        r = c.converse(modelId=MODEL_ID, messages=[{"role": "user", "content": [
            {"image": {"format": _fmt(media_type), "source": {"bytes": base64.b64decode(image_b64)}}},
            {"text": PROMPT}]}], inferenceConfig={"maxTokens": 600, "temperature": 0}, **kw)
        text = "".join(b.get("text", "") for b in r["output"]["message"]["content"])
        dishes = parse_model_json(text)
        return {"dishes": dishes, "source": "bedrock", "model_id": MODEL_ID,
                "note": "AI estimate from the photo. Rough: please check every number before posting."
                if dishes else "The AI could not see any dishes. Please type them in."}
    except Exception as e:  # noqa: BLE001
        return {"dishes": [], "source": "manual", "note": f"Photo estimate unavailable ({type(e).__name__}). "
                                                          "Please type the dishes in."}
