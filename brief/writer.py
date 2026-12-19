"""Word the evening brief. A fixed template always works; Bedrock (with a Guardrail) words it better.

Flow: facts (from code) -> stale check -> Bedrock Converse with Guardrail -> number check -> fall back to
the template if anything fails. The result records which path was used, so the UI can say so.
"""
from __future__ import annotations

import json
import os

from brief.facts import freshness
from brief.verify import check

SYSTEM_PROMPT = (
    "You write a short evening brief for a demand-side planner at an Indian electricity distribution company. "
    "Use ONLY the facts in the JSON you are given. Do not add, estimate or round any number differently; copy "
    "numbers and times exactly as they appear. Do not name or describe individual meters or people. Never suggest "
    "theft, tampering, fraud or faults; flagged meters only 'need a review'. Say that savings are scenario "
    "estimates. At most 80 words, plain sentences, no headings, no bullet points. Start with the decision."
)


def template_brief(f: dict, lang: str = "en") -> str:
    if lang == "hi":
        return (f"आज शाम का निर्णय: पहले '{f['segment_label']}' ({f['segment_meters']} मीटर) से संपर्क करें। "
                f"यह समूह {f['system_peak_start']}-{f['system_peak_end']} के पीक की {f['segment_peak_share_pct']:.0f}% "
                f"ऊर्जा लेता है। अगर ये अपनी पीक खपत का {f['shift_pct']}% {f['dest_start']}-{f['dest_end']} में ले जाएँ, "
                f"तो सिस्टम पीक लगभग {f['peak_cut_kw']} kW ({f['peak_cut_pct']}%) घट सकता है। यह अनुमान है, सत्यापित बचत नहीं। "
                f"{f['meters_to_review']} मीटर समीक्षा के लिए चिह्नित हैं।")
    return (f"Tonight's call: approach {f['segment_label']} first ({f['segment_meters']} meters). They use "
            f"{f['segment_peak_share_pct']:.0f}% of energy in the {f['system_peak_start']}-{f['system_peak_end']} peak. "
            f"If they move {f['shift_pct']}% of that use to {f['dest_start']}-{f['dest_end']}, the system peak could drop "
            f"by about {f['peak_cut_kw']} kW ({f['peak_cut_pct']}%). This is a scenario estimate, not verified savings. "
            f"{f['meters_to_review']} meters are flagged for review.")


def stale_brief(fr: dict, lang: str = "en") -> str:
    if lang == "hi":
        return f"डेटा पुराना है ({fr.get('reason')})। नया डेटा आने तक कोई सलाह नहीं दी जा रही है।"
    return f"No advice tonight: the data is too old to act on ({fr.get('reason')}). Refresh the pipeline first."


def bedrock_text(facts: dict, lang: str, client, model_id: str, guardrail_id: str | None,
                 guardrail_version: str | None) -> tuple[str, dict]:
    lang_line = "Write in Hindi (Devanagari) but keep all numbers in Western digits." if lang == "hi" else "Write in English."
    req = {
        "modelId": model_id,
        "system": [{"text": SYSTEM_PROMPT + " " + lang_line}],
        "messages": [{"role": "user", "content": [{"text": "Facts:\n" + json.dumps(facts, ensure_ascii=False)}]}],
        "inferenceConfig": {"maxTokens": 400, "temperature": 0.2},
    }
    if guardrail_id:
        req["guardrailConfig"] = {"guardrailIdentifier": guardrail_id,
                                  "guardrailVersion": guardrail_version or "DRAFT", "trace": "enabled"}
    resp = client.converse(**req)
    text = "".join(c.get("text", "") for c in resp["output"]["message"]["content"]).strip()
    meta = {"stop_reason": resp.get("stopReason"), "usage": resp.get("usage", {}),
            "guardrail_intervened": resp.get("stopReason") == "guardrail_intervened"}
    return text, meta


def write_brief(facts: dict, lang: str = "en", client=None, model_id: str | None = None,
                guardrail_id: str | None = None, guardrail_version: str | None = None,
                max_age_days: int | None = None, now=None) -> dict:
    max_age = max_age_days if max_age_days is not None else int(os.environ.get("MAX_DATA_AGE_DAYS", 7))
    fr = freshness(facts, now=now, max_age_days=max_age)
    base = {"facts": facts, "freshness": fr, "lang": lang, "model_id": None, "guardrail": bool(guardrail_id),
            "verified": False, "problems": [], "demo_data": facts.get("producer") == "mock"}
    if fr["stale"]:
        return {**base, "text": stale_brief(fr, lang), "source": "refused_stale", "verified": True}
    if client is None or not model_id:
        return {**base, "text": template_brief(facts, lang), "source": "template", "verified": True}
    try:
        text, meta = bedrock_text(facts, lang, client, model_id, guardrail_id, guardrail_version)
    except Exception as e:  # noqa: BLE001
        return {**base, "text": template_brief(facts, lang), "source": "template_after_error",
                "problems": [f"bedrock error: {type(e).__name__}: {e}"[:300]], "verified": True}
    if meta["guardrail_intervened"]:
        return {**base, "text": template_brief(facts, lang), "source": "template_after_guardrail",
                "model_id": model_id, "problems": ["guardrail intervened"], "verified": True, "bedrock": meta}
    problems = check(text, facts)
    if problems:
        return {**base, "text": template_brief(facts, lang), "source": "template_after_check", "model_id": model_id,
                "problems": problems, "verified": True, "rejected_text": text, "bedrock": meta}
    return {**base, "text": text, "source": "bedrock", "model_id": model_id, "verified": True, "bedrock": meta}
