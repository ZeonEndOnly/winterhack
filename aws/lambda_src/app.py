"""GRID DNA API on AWS Lambda (behind API Gateway HTTP API).

Routes
  GET  /health                      liveness + data freshness
  GET  /decision                    tonight's decision: facts (computed by code), freshness, latest stored brief
  POST /simulate                    {"group","day_type","shift_pct","participation","peak":[..],"dest":[..]}
  POST /brief                       {"lang":"en"|"hi"} -> Bedrock-worded, Guardrail-checked, number-verified brief
  POST /speak                       {"lang"} -> the latest stored brief (never caller text) read aloud by Amazon Polly (mp3, base64)
Scheduled (EventBridge)            precompute tonight's brief in English and Hindi before the evening peak

Environment: ARTIFACTS_BUCKET, BUNDLE_KEY, BRIEFS_TABLE, BEDROCK_MODEL_ID, GUARDRAIL_ID, GUARDRAIL_VERSION,
MAX_DATA_AGE_DAYS. Data lives in S3 (api_bundle.json written by aws/export_bundle.py).
"""
from __future__ import annotations

import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3

from brief.facts import freshness
from brief.writer import template_brief, write_brief
from sim_core import simulate, system_effect

IST = timezone(timedelta(hours=5, minutes=30))
LOCAL_BUNDLE = os.environ.get("LOCAL_BUNDLE")          # set by aws/local_api.py: no AWS calls at all
_s3 = None if LOCAL_BUNDLE else boto3.client("s3")
_ddb = None if LOCAL_BUNDLE else boto3.resource("dynamodb")
_bedrock = None if LOCAL_BUNDLE else boto3.client("bedrock-runtime")
_polly = None if LOCAL_BUNDLE else boto3.client("polly")
VOICE = {"en": ("Kajal", "en-IN"), "hi": ("Kajal", "hi-IN")}   # Polly neural voice that speaks Indian English and Hindi
_cache: dict = {"etag": None, "bundle": None, "checked": 0.0}
_memory: list[dict] = []


def _now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def bundle() -> dict:
    """Read api_bundle.json from S3, re-checking the ETag at most every 60 s."""
    if LOCAL_BUNDLE:
        if _cache["bundle"] is None:
            _cache["bundle"] = json.loads(open(LOCAL_BUNDLE, encoding="utf-8").read())
            _cache["last_modified"] = datetime.fromtimestamp(os.path.getmtime(LOCAL_BUNDLE)).isoformat()
        return _cache["bundle"]
    if _cache["bundle"] is None or time.time() - _cache["checked"] > 60:
        b, k = os.environ["ARTIFACTS_BUCKET"], os.environ.get("BUNDLE_KEY", "artifacts/api_bundle.json")
        head = _s3.head_object(Bucket=b, Key=k)
        if head["ETag"] != _cache["etag"]:
            _cache["bundle"] = json.loads(_s3.get_object(Bucket=b, Key=k)["Body"].read())
            _cache["etag"] = head["ETag"]
            _cache["last_modified"] = head["LastModified"].isoformat()
        _cache["checked"] = time.time()
    return _cache["bundle"]


def _resp(code: int, body) -> dict:
    return {"statusCode": code, "headers": {"content-type": "application/json", "access-control-allow-origin": "*"},
            "body": json.dumps(body, default=str, ensure_ascii=False)}


def _table():
    return _ddb.Table(os.environ["BRIEFS_TABLE"])


def _store(brief: dict, trigger: str) -> dict:
    item = {"pk": f"brief#{brief['lang']}", "sk": _now_ist().isoformat(timespec="seconds"),
            "id": str(uuid.uuid4()), "trigger": trigger, "text": brief["text"], "source": brief["source"],
            "model_id": brief.get("model_id") or "-", "guardrail": brief["guardrail"], "verified": brief["verified"],
            "problems": brief.get("problems", []), "data_built_at": brief["facts"].get("built_at"),
            "demo_data": brief.get("demo_data", False)}
    if LOCAL_BUNDLE:
        _memory.append(item)
    else:
        _table().put_item(Item=json.loads(json.dumps(item), parse_float=Decimal))
    return item


def _latest(lang: str):
    if LOCAL_BUNDLE:
        hits = [m for m in _memory if m["pk"] == f"brief#{lang}"]
        return hits[-1] if hits else None
    from boto3.dynamodb.conditions import Key
    r = _table().query(KeyConditionExpression=Key("pk").eq(f"brief#{lang}"), ScanIndexForward=False, Limit=1)
    return r["Items"][0] if r.get("Items") else None


def make_brief(lang: str, trigger: str) -> dict:
    b = bundle()
    br = write_brief(b["facts"], lang=lang, client=_bedrock, model_id=os.environ.get("BEDROCK_MODEL_ID"),
                     guardrail_id=os.environ.get("GUARDRAIL_ID"), guardrail_version=os.environ.get("GUARDRAIL_VERSION"),
                     now=_now_ist())
    br["stored"] = _store(br, trigger)
    return br


def route(method: str, path: str, body: dict) -> dict:
    if path == "/health":
        b = bundle()
        return _resp(200, {"ok": True, "freshness": freshness(b["facts"], now=_now_ist()),
                           "producer": b["manifest"].get("producer"), "s3_last_modified": _cache.get("last_modified")})
    if path == "/decision":
        b = bundle()
        f = b["facts"]
        lang = (body or {}).get("lang", "en")
        return _resp(200, {"facts": f, "freshness": freshness(f, now=_now_ist()), "template_brief": template_brief(f, lang),
                           "model_configured": bool(os.environ.get("BEDROCK_MODEL_ID")),
                           "latest_brief": _latest(lang), "recommendations": b["recommendations"],
                           "source": {"bucket": os.environ.get("ARTIFACTS_BUCKET", "local"), "s3_last_modified": _cache.get("last_modified"),
                                      "producer": b["manifest"].get("producer")}})
    if path == "/simulate" and method == "POST":
        b = bundle()
        g, d = body.get("group"), body.get("day_type", "weekday")
        if g not in b["curves"] or d not in b["curves"][g]:
            return _resp(400, {"error": f"unknown group/day_type {g}/{d}", "groups": list(b["curves"])})
        peak = tuple(body.get("peak") or b["windows"]["peak"])
        dest = tuple(body.get("dest") or b["windows"]["offpeak_destinations"][0])
        try:
            r = simulate(b["curves"][g][d], peak, dest, float(body.get("shift_pct", 10)),
                         float(body.get("participation", 1.0)), b["interval_minutes"])
        except ValueError as e:
            return _resp(400, {"error": str(e)})
        r.update(system_effect(b["curves"]["all"][d], r))
        r["group_label"] = b["labels"].get(g, g)
        return _resp(200, r)
    if path == "/speak" and method == "POST":
        import base64
        lang = (body or {}).get("lang", "en")
        # Only speak the stored brief or the template, never caller-supplied text (keeps Polly use bounded).
        text = ((_latest(lang) or {}).get("text")) or template_brief(bundle()["facts"], lang)
        if _polly is None:
            return _resp(501, {"error": "speech needs Amazon Polly (not available in local mode)"})
        voice, code = VOICE.get(lang, VOICE["en"])
        audio = _polly.synthesize_speech(Text=text, VoiceId=voice, LanguageCode=code, Engine="neural", OutputFormat="mp3")
        return _resp(200, {"voice": voice, "language": code, "mp3_base64": base64.b64encode(audio["AudioStream"].read()).decode()})
    if path == "/brief" and method == "POST":
        return _resp(200, make_brief((body or {}).get("lang", "en"), "api"))
    return _resp(404, {"error": f"no route {method} {path}"})


def handler(event, context):
    if event.get("source") == "aws.events" or event.get("trigger") == "schedule":
        return {"briefs": [make_brief(lang, "schedule")["source"] for lang in ("en", "hi")]}
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    stage = event.get("requestContext", {}).get("stage")
    if stage and stage != "$default" and path.startswith(f"/{stage}"):
        path = path[len(stage) + 1:]
    body = {}
    if event.get("body"):
        try:
            body = json.loads(event["body"])
        except json.JSONDecodeError:
            return _resp(400, {"error": "body must be JSON"})
    if method == "GET" and event.get("queryStringParameters"):
        body = dict(event["queryStringParameters"])
    try:
        return route(method, path, body)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR {type(e).__name__}: {e}")
        return _resp(500, {"error": type(e).__name__})
