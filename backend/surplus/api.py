"""HTTP API (API Gateway HTTP API -> Lambda) and the Step Functions / Scheduler entry points.

Also serves the web app itself (index.html, app.js, styles.css), so one HTTPS URL is the whole product and no public
bucket or CloudFront is needed.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import uuid
from datetime import timedelta
from pathlib import Path

from . import estimate, explain, forecast, fssai, impact, weather, workflow
from .clock import iso, now, parse
from .rules import SAFETY_MARGIN_MIN, can_deliver, looks_nonveg
from .store import get_store, load_seed

WEB = Path(os.environ.get("SURPLUS_WEB_DIR", Path(__file__).resolve().parents[2] / "web"))
if not WEB.exists():
    WEB = Path(__file__).resolve().parent / "web"
PHOTO_BUCKET = os.environ.get("PHOTO_BUCKET", "")
STATE_MACHINE_ARN = os.environ.get("STATE_MACHINE_ARN", "")
LOCAL_PHOTOS = Path(os.environ.get("SURPLUS_LOCAL_PHOTOS", "local_photos"))
MAX_PHOTO_BYTES = 4_500_000


class BadRequest(Exception):
    pass


def _resp(code: int, body, ctype: str = "application/json", b64: bool = False, headers: dict | None = None) -> dict:
    if ctype == "application/json":
        body = json.dumps(body, ensure_ascii=False, default=str)
    return {"statusCode": code, "headers": {"content-type": ctype, "cache-control": "no-store", **(headers or {})},
            "body": body, "isBase64Encoded": b64}


# ---------- photos ----------
def _save_photo(b64: str, kind: str, media_type: str = "image/jpeg") -> str:
    try:
        raw = base64.b64decode(b64, validate=True)
    except (ValueError, TypeError):
        raise BadRequest("The photo could not be read. Please try another photo.") from None
    if len(raw) > MAX_PHOTO_BYTES:
        raise BadRequest("Photo is too large. Please use a smaller photo (under 4 MB).")
    ext = {"image/png": "png", "image/webp": "webp"}.get(media_type, "jpg")
    key = f"photos/{now().strftime('%Y-%m-%d')}/{kind}-{uuid.uuid4().hex[:10]}.{ext}"
    if PHOTO_BUCKET:
        import boto3
        boto3.client("s3").put_object(Bucket=PHOTO_BUCKET, Key=key, Body=raw, ContentType=media_type)
    else:
        p = LOCAL_PHOTOS / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
    return key


# ---------- validation ----------
def _clean_dishes(dishes) -> list[dict]:
    if not isinstance(dishes, list) or not dishes:
        raise BadRequest("Add at least one dish.")
    if len(dishes) > 12:
        raise BadRequest("At most 12 dishes per post.")
    out, t = [], now()
    for d in dishes:
        name = str(d.get("name", "")).strip()[:60]
        if not name:
            raise BadRequest("Every dish needs a name.")
        try:
            servings = int(d.get("servings", 0))
        except (TypeError, ValueError):
            raise BadRequest(f"Servings for {name} must be a number.") from None
        if not 1 <= servings <= 1500:
            raise BadRequest(f"Servings for {name} must be between 1 and 1500.")
        try:
            cooked = parse(d["cooked_at"])
            off = parse(d["off_heat_at"]) if d.get("kept_hot") and d.get("off_heat_at") else None
        except (KeyError, ValueError):
            raise BadRequest(f"Tell us when {name} was cooked.") from None
        if cooked > t + timedelta(minutes=10) or (off and off > t + timedelta(minutes=10)):
            raise BadRequest(f"The time for {name} is in the future.")
        if off and off < cooked:
            raise BadRequest(f"{name}: it can't leave the heat before it was cooked.")
        veg = d.get("veg")
        if not isinstance(veg, bool):
            raise BadRequest(f"Say whether {name} is veg or non-veg.")
        if veg and looks_nonveg(name):
            veg = False                      # fail safe: never send meat, fish or egg to a veg-only place
        out.append({"name": name, "veg": veg, "servings": servings,
                     "cooked_at": iso(cooked), "kept_hot": bool(d.get("kept_hot")),
                     "off_heat_at": iso(off) if off else None,
                     "estimated_by": d.get("estimated_by", "caterer"),
                     "ai_estimate": d.get("ai_estimate")})
    return out


def _clean_venue(v) -> dict:
    try:
        lat, lon = float(v["lat"]), float(v["lon"])
    except (KeyError, TypeError, ValueError):
        raise BadRequest("Venue location is missing.") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise BadRequest("Venue location is not valid.")
    return {"name": str(v.get("name", "Venue"))[:80], "address": str(v.get("address", ""))[:160], "lat": lat, "lon": lon}


# ---------- rescue lifecycle ----------
def create_rescue(body: dict) -> dict:
    store = get_store()
    rescue = {"id": "SS-" + uuid.uuid4().hex[:6].upper(), "created_at": iso(now()), "status": "posted",
              "donor": {"name": str((body.get("donor") or {}).get("name", "Caterer"))[:80]},
              "venue": _clean_venue(body.get("venue") or {}), "dishes": _clean_dishes(body.get("dishes")),
              "photo_key": str(body["photo_key"])[:120] if body.get("photo_key") else None, "pickups": [], "timeline": []}
    workflow._log(rescue, "posted", by=rescue["donor"]["name"])
    store.put_rescue(rescue)
    if STATE_MACHINE_ARN:
        try:
            import boto3
            r = boto3.client("stepfunctions").start_sync_execution(
                stateMachineArn=STATE_MACHINE_ARN, name=rescue["id"] + "-" + uuid.uuid4().hex[:4],
                input=json.dumps({"rescue_id": rescue["id"]}))
            if r.get("status") == "SUCCEEDED":
                return store.get_rescue(rescue["id"])
            error = r.get("error") or r.get("status")
        except Exception as e:  # noqa: BLE001  (throttled or unreachable: the caterer still gets an answer)
            error = type(e).__name__
        # Same steps, same code, run in this Lambda; the timeline says so.
        rescue = store.get_rescue(rescue["id"])
        workflow._log(rescue, "workflow_fallback", error=error)
    rescue = workflow.run_all(rescue)
    store.put_rescue(rescue)
    return rescue


def _find_drop(rescue: dict, drop_id: str) -> dict:
    for d in rescue.get("drops", []):
        if d["drop_id"] == drop_id:
            return d
    raise BadRequest("No such drop.")


def pickup(rescue: dict, drop_id: str, body: dict) -> dict:
    d = _find_drop(rescue, drop_id)
    if d["status"] not in {"dispatched", "needs_volunteer"}:
        raise BadRequest(f"This drop is {d['status'].replace('_', ' ')}, it can't be picked up.")
    first_close = min(parse(i["closes_at"]) for i in d["items"])
    if now() >= first_close:
        d["status"] = "expired"
        d["note"] = "Not picked up before the safety window closed. Do not collect this food."
        workflow._log(rescue, "pickup_refused", drop=drop_id, reason="window closed")
        workflow.close_if_done(rescue)
        get_store().put_rescue(rescue)          # keep the expiry even though the request fails
        raise BadRequest("The safety window has closed. Do not collect this food.")
    if body.get("food_ok") and not can_deliver(iso(first_close), now() + timedelta(minutes=d["drive_min"])):
        raise BadRequest(f"Not enough time left: the food would reach {d['recipient']} less than "
                         f"{SAFETY_MARGIN_MIN} min before its safety window closes. Do not collect it.")
    temp = body.get("temp_c")
    try:
        temp = float(temp) if temp not in (None, "") else None
    except (TypeError, ValueError):
        raise BadRequest("Food temperature must be a number in °C.") from None
    if temp is not None and not -30 <= temp <= 120:
        raise BadRequest("Food temperature must be between -30 and 120 °C.")
    entry = {"drop_id": drop_id, "at": iso(now()), "volunteer": str(body.get("volunteer") or d.get("volunteer") or "")[:80],
             "food_ok": bool(body.get("food_ok")), "temp_c": temp}
    rescue["pickups"].append(entry)
    if not entry["food_ok"]:
        d["status"] = "rejected_at_pickup"
        d["note"] = "Volunteer did not accept the food at pickup (looked, smelled or felt unsafe)."
        workflow.close_if_done(rescue)
    else:
        d["status"] = "picked_up"
        d["picked_up_at"] = entry["at"]
    workflow._log(rescue, "pickup", drop=drop_id, ok=entry["food_ok"])
    return rescue


def deliver(rescue: dict, drop_id: str, body: dict) -> dict:
    d = _find_drop(rescue, drop_id)
    if d["status"] != "picked_up":
        raise BadRequest("Mark it picked up first.")
    first_close = min(parse(i["closes_at"]) for i in d["items"])
    if now() > first_close:
        d["status"] = "expired"
        d["note"] = "Arrived after the safety window closed. It must not be served."
        workflow._log(rescue, "delivery_refused", drop=drop_id, reason="window closed")
        workflow.close_if_done(rescue)
        get_store().put_rescue(rescue)
        raise BadRequest("The safety window closed before delivery. Do not serve this food.")
    try:
        served = int(body.get("served", d["servings"]))
    except (TypeError, ValueError):
        raise BadRequest("Servings handed over must be a number.") from None
    if not 0 <= served <= d["servings"]:
        raise BadRequest(f"Servings handed over must be between 0 and {d['servings']}.")
    photo = _save_photo(body["photo_b64"], "delivery", body.get("media_type", "image/jpeg")) if body.get("photo_b64") else None
    d["delivered"] = {"at": iso(now()), "served": served, "photo_key": photo}
    d["status"] = "delivered"
    workflow._log(rescue, "delivered", drop=drop_id, served=served)
    get_store().put_donation(donation_record(rescue, d))
    workflow.close_if_done(rescue)
    return rescue


def donation_record(rescue: dict, drop: dict) -> dict:
    """The FSSAI Schedule 2 log entry for one delivered drop, kept as its own item."""
    one = dict(rescue, drops=[drop])
    return {"id": f"{rescue['id']}#{drop['drop_id']}", "rescue_id": rescue["id"], "drop_id": drop["drop_id"],
            "recipient_id": drop.get("recipient_id"), "served": drop["delivered"]["served"],
            "delivered_at": drop["delivered"]["at"], "rows": fssai.record(one)}


def _light(r: dict) -> dict:
    return {k: r.get(k) for k in ("id", "created_at", "status", "donor", "venue", "summary", "drops", "unplaced",
                                  "dishes", "cold_night", "receipt", "recheck_at")}


def bootstrap() -> dict:
    seed = load_seed()
    store = get_store()
    v = seed["demo_venue"]
    rescues = store.list_rescues()
    return {"now": iso(now()), "demo_venue": v, "city": seed["city"], "seed_note": seed["note"],
            "recipients": store.recipients(), "volunteers": store.volunteers(),
            "cold_night": weather.cold_night(v["lat"], v["lon"]), "forecast": forecast.upcoming(rescues),
            "impact": impact.totals(rescues),
            "features": {"photo_estimate": bool(estimate.MODEL_ID), "ai_wording": bool(explain.MODEL_ID),
                         "location_service": os.environ.get("SURPLUS_USE_LOCATION") == "1",
                         "workflow": "AWS Step Functions" if STATE_MACHINE_ARN else "local",
                         "storage": "Amazon DynamoDB" if os.environ.get("TABLE_NAME") else "local file"}}


# ---------- router ----------
def route(method: str, path: str, body: dict, raw_body: str = "") -> dict:
    store = get_store()
    if method == "GET" and not path.startswith("/api/"):
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        f = (WEB / name).resolve()
        if WEB.resolve() not in f.parents or not f.is_file():
            return _resp(404, {"error": "not found"})
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        return _resp(200, f.read_text(encoding="utf-8"), ctype + ("; charset=utf-8" if ctype.startswith("text") or "javascript" in ctype else ""))
    if path == "/api/health":
        return _resp(200, {"ok": True, "time": iso(now())})
    if path == "/api/bootstrap" and method == "GET":
        return _resp(200, bootstrap())
    if path == "/api/estimate" and method == "POST":
        if not body.get("image_b64"):
            raise BadRequest("No photo received.")
        key = _save_photo(body["image_b64"], "surplus", body.get("media_type", "image/jpeg"))
        est = estimate.from_photo(body["image_b64"], body.get("media_type", "image/jpeg"))
        return _resp(200, {**est, "photo_key": key})
    if path == "/api/rescues" and method == "POST":
        return _resp(201, create_rescue(body))
    if path == "/api/rescues" and method == "GET":
        return _resp(200, [_light(r) for r in store.list_rescues()[:50]])
    if path == "/api/impact":
        return _resp(200, impact.totals(store.list_rescues()))
    if path == "/api/forecast":
        return _resp(200, forecast.upcoming(store.list_rescues()))
    if path == "/api/explain" and method == "POST":
        return _resp(200, explain.reword(str(body.get("text", ""))[:600], body.get("lang", "en")))
    m = re.fullmatch(r"/api/rescues/([A-Z0-9-]+)(/.*)?", path)
    if m:
        rescue = store.get_rescue(m.group(1))
        if not rescue:
            return _resp(404, {"error": "No such rescue."})
        rest = m.group(2) or ""
        if rest == "" and method == "GET":
            return _resp(200, rescue)
        if rest == "/fssai" and method == "GET":
            return _resp(200, {"fields": fssai.FIELDS, "rows": fssai.record(rescue)})
        if rest == "/fssai.pdf" and method == "GET":
            return _resp(200, base64.b64encode(fssai.pdf(rescue)).decode(), "application/pdf", b64=True,
                         headers={"content-disposition": f'inline; filename="donation-{rescue["id"]}.pdf"'})
        if rest == "/recheck" and method == "POST":
            rescue = workflow.recheck(rescue)
            store.put_rescue(rescue)
            return _resp(200, rescue)
        dm = re.fullmatch(r"/drops/(D\d+)/(pickup|deliver)", rest)
        if dm and method == "POST":
            rescue = (pickup if dm.group(2) == "pickup" else deliver)(rescue, dm.group(1), body)
            store.put_rescue(rescue)
            return _resp(200, rescue)
    return _resp(404, {"error": "not found"})


def handler(event, context=None):
    # Step Functions task: {"step": "...", "rescue_id": "..."}
    if isinstance(event, dict) and "step" in event:
        store = get_store()
        r = store.get_rescue(event["rescue_id"])
        r = workflow.STEPS[event["step"]](r)
        store.put_rescue(r)
        return {"rescue_id": r["id"], "status": r["status"]}
    # Deploy script: {"seed": true} loads the mock Vijayawada recipients and volunteers into DynamoDB
    if isinstance(event, dict) and event.get("seed"):
        s = get_store()
        if hasattr(s, "seed"):
            s.seed()
        return {"seeded": True, "recipients": len(s.recipients()), "volunteers": len(s.volunteers())}
    # Deploy script --reset-demo: {"reset_demo": true} clears rescues so recording starts with every volunteer free
    if isinstance(event, dict) and event.get("reset_demo"):
        s = get_store()
        s.reset()
        return {"reset": True, "rescues": len(s.list_rescues())}
    # EventBridge Scheduler: {"recheck": "<id>"}
    if isinstance(event, dict) and "recheck" in event:
        store = get_store()
        r = store.get_rescue(event["recheck"])
        if r:
            store.put_rescue(workflow.recheck(r))
        return {"ok": True}
    # HTTP API (payload v2)
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    raw = event.get("body") or ""
    if event.get("isBase64Encoded") and raw:
        raw = base64.b64decode(raw).decode("utf-8", "replace")
    try:
        body = json.loads(raw) if raw else {}
        if not isinstance(body, dict):
            raise BadRequest("Body must be a JSON object.")
        return route(method, path, body, raw)
    except BadRequest as e:
        return _resp(400, {"error": str(e)})
    except json.JSONDecodeError:
        return _resp(400, {"error": "Body is not valid JSON."})
    except Exception as e:  # noqa: BLE001  (log for CloudWatch, plain message for the user)
        import traceback
        traceback.print_exc()
        return _resp(500, {"error": f"Something went wrong on our side ({type(e).__name__}). Please try again."})
