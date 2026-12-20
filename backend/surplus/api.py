"""HTTP API (API Gateway HTTP API -> Lambda) and the Step Functions / Scheduler entry points.

Also serves the web app itself (everything in web/), so one HTTPS URL is the whole product and no public
bucket or CloudFront is needed.
"""
from __future__ import annotations

import base64
import json
import os
import re
import traceback

from . import rescues, workflow
from .core import forecast, fssai, impact
from .core.clock import iso, now
from .errors import BadRequest, Conflict
from .paths import asset_dir
from .services import estimate, explain, photos, weather
from .store import get_store, load_seed

WEB = asset_dir("web").resolve()
# Fixed here because the system's own list differs by machine and browsers refuse scripts sent with the wrong type.
WEB_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
             ".svg": "image/svg+xml; charset=utf-8"}
SECURITY_HEADERS = {
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "x-frame-options": "DENY",
    "content-security-policy": "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; "
                               "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
}

def _resp(code: int, body, ctype: str = "application/json", b64: bool = False, headers: dict | None = None) -> dict:
    if ctype == "application/json":
        body = json.dumps(body, ensure_ascii=False, default=str)
    return {"statusCode": code, "headers": {"content-type": ctype, **SECURITY_HEADERS, **(headers or {})},
            "body": body, "isBase64Encoded": b64}

# ---------- pages ----------
def _web_file(path: str) -> dict:
    f = (WEB / (path.lstrip("/") or "index.html")).resolve()
    if WEB not in f.parents or not f.is_file():
        return _resp(404, {"error": "not found"})
    if f.suffix == ".woff2":
        return _resp(200, base64.b64encode(f.read_bytes()).decode(), "font/woff2", b64=True,
                     headers={"cache-control": "public, max-age=86400"})
    if f.suffix not in WEB_TYPES:
        return _resp(404, {"error": "not found"})
    return _resp(200, f.read_text(encoding="utf-8"), WEB_TYPES[f.suffix])

def _light(r: dict) -> dict:
    return {k: r.get(k) for k in ("id", "created_at", "status", "donor", "venue", "summary", "drops", "unplaced",
                                  "dishes", "cold_night", "receipt", "recheck_at")}

def bootstrap() -> dict:
    """Everything the page needs on load, including which features are switched on."""
    seed, store = load_seed(), get_store()
    v, all_rescues = seed["demo_venue"], store.list_rescues()
    return {"now": iso(now()), "demo_venue": v, "city": seed["city"], "seed_note": seed["note"],
            "recipients": store.recipients(), "volunteers": store.volunteers(),
            "cold_night": weather.cold_night(v["lat"], v["lon"]), "forecast": forecast.upcoming(all_rescues),
            "impact": impact.totals(all_rescues),
            "features": {"photo_estimate": bool(estimate.MODEL_ID), "ai_wording": bool(explain.MODEL_ID),
                         "location_service": os.environ.get("SURPLUS_USE_LOCATION") == "1",
                         "workflow": "AWS Step Functions" if rescues.STATE_MACHINE_ARN else "local",
                         "storage": "Amazon DynamoDB" if os.environ.get("TABLE_NAME") else "local file"}}

# ---------- router ----------
def route(method: str, path: str, body: dict) -> dict:
    if not path.startswith("/api/"):
        return _web_file(path) if method == "GET" else _resp(404, {"error": "not found"})
    key = f"{method} {path}"
    if key == "GET /api/health":
        return _resp(200, {"ok": True, "time": iso(now())})
    if key == "GET /api/bootstrap":
        return _resp(200, bootstrap())
    if key == "GET /api/rescues":
        return _resp(200, [_light(r) for r in get_store().list_rescues()[:50]])
    if key == "POST /api/rescues":
        return _resp(201, rescues.create(body))
    if key == "GET /api/impact":
        return _resp(200, impact.totals(get_store().list_rescues()))
    if key == "GET /api/forecast":
        return _resp(200, forecast.upcoming(get_store().list_rescues()))
    if key == "POST /api/estimate":
        if not body.get("image_b64"):
            raise BadRequest("No photo received.")
        media_type = body.get("media_type") or "image/jpeg"
        photo_key = photos.save(body["image_b64"], "surplus", media_type)
        return _resp(200, {**estimate.from_photo(body["image_b64"], media_type), "photo_key": photo_key})
    if key == "POST /api/explain":
        return _resp(200, explain.reword(str(body.get("text", ""))[:600], str(body.get("lang", "en"))))
    m = re.fullmatch(r"/api/rescues/([A-Z0-9-]+)(/.*)?", path)
    if m:
        return _rescue_route(method, m.group(1), m.group(2) or "", body)
    return _resp(404, {"error": "not found"})

def _rescue_route(method: str, rescue_id: str, rest: str, body: dict) -> dict:
    rescue = get_store().get_rescue(rescue_id)
    if not rescue:
        return _resp(404, {"error": "No such rescue."})
    if method == "GET" and rest == "":
        return _resp(200, rescue)
    if method == "GET" and rest == "/fssai":
        return _resp(200, {"fields": fssai.FIELDS, "rows": fssai.record(rescue)})
    if method == "GET" and rest == "/fssai.pdf":
        return _resp(200, base64.b64encode(fssai.pdf(rescue)).decode(), "application/pdf", b64=True,
                     headers={"content-disposition": f'inline; filename="donation-{rescue_id}.pdf"'})
    if method == "POST" and rest == "/recheck":
        return _resp(200, rescues.update(rescue_id, workflow.recheck))
    m = re.fullmatch(r"/drops/(D\d+)/(pickup|deliver)", rest)
    if m and method == "POST":
        action = rescues.pickup if m.group(2) == "pickup" else rescues.deliver
        return _resp(200, action(rescue_id, m.group(1), body))
    return _resp(404, {"error": "not found"})

# ---------- entry points ----------
def _direct(event: dict) -> dict | None:
    """Calls that do not come over HTTP. API Gateway can't produce these shapes, so the public can't reach them."""
    if "step" in event:                     # Step Functions task: {"step": "...", "rescue_id": "..."}
        r = rescues.update(event["rescue_id"], workflow.STEPS[event["step"]], tries=1)
        return {"rescue_id": r["id"], "status": r["status"]}
    if "recheck" in event:                  # EventBridge Scheduler: {"recheck": "<id>"}
        if get_store().get_rescue(event["recheck"]):
            rescues.update(event["recheck"], workflow.recheck)
        return {"ok": True}
    if event.get("seed"):                   # deploy script: load recipients and volunteers
        s = get_store()
        s.seed()
        return {"seeded": True, "recipients": len(s.recipients()), "volunteers": len(s.volunteers())}
    if event.get("reset_demo"):             # deploy script --reset-demo: clear rescues
        s = get_store()
        s.reset()
        return {"reset": True, "rescues": len(s.list_rescues())}
    return None

def handler(event, context=None):
    direct = _direct(event)
    if direct is not None:
        return direct
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    raw = event.get("body") or ""
    if event.get("isBase64Encoded") and raw:
        raw = base64.b64decode(raw).decode("utf-8", "replace")
    try:
        body = json.loads(raw) if raw else {}
        if not isinstance(body, dict):
            raise BadRequest("Body must be a JSON object.")
        return route(method, path, body)
    except BadRequest as e:
        return _resp(400, {"error": str(e)})
    except json.JSONDecodeError:
        return _resp(400, {"error": "Body is not valid JSON."})
    except Conflict as e:
        return _resp(409, {"error": str(e) or "Please try again."})
    except Exception:  # noqa: BLE001  (details go to CloudWatch, a plain message goes to the user)
        traceback.print_exc()
        return _resp(500, {"error": "Something went wrong on our side. Please try again."})
