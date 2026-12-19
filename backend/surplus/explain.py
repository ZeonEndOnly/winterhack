"""Optional: Bedrock rewords the code-built 'why this recipient' line for a volunteer, in English or Telugu/Hindi.

The AI may only reword. A checker compares every number and time in the AI text with the original; if anything is
new or missing, or the Guardrail intervenes, the original sentence is used. With no model configured, the original
sentence is used and nothing is sent anywhere.
"""
from __future__ import annotations

import os
import re

MODEL_ID = os.environ.get("BEDROCK_TEXT_MODEL_ID", "")
GUARDRAIL_ID = os.environ.get("GUARDRAIL_ID", "")
GUARDRAIL_VERSION = os.environ.get("GUARDRAIL_VERSION", "DRAFT")
_NUM = re.compile(r"\d+(?:[.:]\d+)?")


def numbers(s: str) -> list[str]:
    return sorted(_NUM.findall(s))


def check(original: str, worded: str) -> bool:
    return numbers(original) == numbers(worded)


def reword(text: str, lang: str = "en", client=None) -> dict:
    if not MODEL_ID and client is None:
        return {"text": text, "source": "template"}
    target = {"en": "simple English", "hi": "simple Hindi (Devanagari)", "te": "simple Telugu"}.get(lang, "simple English")
    prompt = (f"Rewrite this note for a volunteer delivering donated food, in {target}, in at most two short "
              f"sentences. Keep every number and time exactly as written. Do not add facts.\n\n{text}")
    try:
        import boto3
        c = client or boto3.client("bedrock-runtime")
        kw = {"guardrailConfig": {"guardrailIdentifier": GUARDRAIL_ID, "guardrailVersion": GUARDRAIL_VERSION}} \
            if GUARDRAIL_ID else {}
        r = c.converse(modelId=MODEL_ID or "test-model", messages=[{"role": "user", "content": [{"text": prompt}]}],
                       inferenceConfig={"maxTokens": 200, "temperature": 0}, **kw)
        if r.get("stopReason") == "guardrail_intervened":
            return {"text": text, "source": "template_after_guardrail"}
        out = "".join(b.get("text", "") for b in r["output"]["message"]["content"]).strip()
        if not out or not check(text, out):
            return {"text": text, "source": "template_after_check"}
        return {"text": out, "source": "bedrock", "model_id": MODEL_ID}
    except Exception:  # noqa: BLE001
        return {"text": text, "source": "template_after_error"}
