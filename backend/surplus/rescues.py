"""The life of one rescue after it is posted: create, pick up, deliver. People move it on; the rules decide what is allowed."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from datetime import timedelta
from typing import Callable

from . import workflow
from .core import fssai
from .core.clock import iso, now, parse
from .core.rules import SAFETY_MARGIN_MIN, can_deliver
from .errors import BadRequest, Conflict
from .services import photos
from .store import get_store
from .validation import clean_dishes, clean_donor, clean_venue

STATE_MACHINE_ARN = os.environ.get("STATE_MACHINE_ARN", "")
IN_PROGRESS = {"posted", "triaged", "matched"}
STUCK_AFTER = timedelta(seconds=60)


# ---------- post ----------
def create(body: dict) -> dict:
    """Save the post, then run the workflow. The same `request_id` sent twice returns the first rescue."""
    store = get_store()
    request_id = str(body.get("request_id") or "")
    if not re.fullmatch(r"[A-Za-z0-9.-]{8,64}", request_id):
        request_id = uuid.uuid4().hex
    rescue = {"id": "SS-" + hashlib.sha256(request_id.encode()).hexdigest()[:6].upper(), "request_id": request_id,
              "created_at": iso(now()), "status": "posted", "donor": clean_donor(body.get("donor")),
              "venue": clean_venue(body.get("venue") or {}), "dishes": clean_dishes(body.get("dishes")),
              "photo_key": str(body["photo_key"])[:120] if body.get("photo_key") else None, "pickups": [], "timeline": []}
    workflow.log(rescue, "posted", by=rescue["donor"]["name"])
    try:
        store.put_rescue(rescue)
    except Conflict:
        first = store.get_rescue(rescue["id"])
        if first and first.get("request_id") == request_id:
            return _finish_first(first)
        raise                                       # two different posts drew the same short id: ask to retry
    return _run(rescue)


def _finish_first(rescue: dict) -> dict:
    """A repeat of a post we already have: wait for the first run and return its answer."""
    for _ in range(10):
        if rescue["status"] not in IN_PROGRESS:
            return rescue
        if now() - parse(rescue["created_at"]) > STUCK_AFTER:
            return _run_here(rescue)                # the first run died half-way
        time.sleep(1)
        rescue = get_store().get_rescue(rescue["id"])
    raise Conflict("This post is still being processed. Please try again in a moment.")


def _run(rescue: dict) -> dict:
    if not STATE_MACHINE_ARN:
        return _run_here(rescue)
    try:
        import boto3
        r = boto3.client("stepfunctions").start_sync_execution(
            stateMachineArn=STATE_MACHINE_ARN, name=rescue["id"] + "-" + uuid.uuid4().hex[:4],
            input=json.dumps({"rescue_id": rescue["id"]}))
        if r.get("status") == "SUCCEEDED":
            return get_store().get_rescue(rescue["id"])
        error = r.get("error") or r.get("status")
    except Exception as e:  # noqa: BLE001  (throttled or unreachable: the caterer still gets an answer)
        error = type(e).__name__
    # Same steps, same code, run in this Lambda; the timeline says so.
    rescue = get_store().get_rescue(rescue["id"])
    workflow.log(rescue, "workflow_fallback", error=error)
    return _run_here(rescue)


def _run_here(rescue: dict) -> dict:
    rescue = workflow.run_all(rescue)
    try:
        get_store().put_rescue(rescue)
    except Conflict:                                # the other run finished first; its answer stands
        return get_store().get_rescue(rescue["id"])
    return rescue


# ---------- change one rescue safely ----------
def update(rescue_id: str, change: Callable[[dict], dict], tries: int = 4) -> dict:
    """Load, change, save. If someone saved in between, start again from their version, so no update is lost."""
    store = get_store()
    for _ in range(tries):
        try:
            rescue = change(store.get_rescue(rescue_id))
            store.put_rescue(rescue)
            return rescue
        except Conflict:
            continue
    raise Conflict("Someone else is updating this rescue. Please try again.")


def _find_drop(rescue: dict, drop_id: str) -> dict:
    for d in rescue.get("drops", []):
        if d["drop_id"] == drop_id:
            return d
    raise BadRequest("No such drop.")


def _first_close(drop: dict):
    return min(parse(i["closes_at"]) for i in drop["items"])


def _expire(rescue: dict, drop: dict, event: str, note: str) -> None:
    """Keep the expiry even though the request itself is refused."""
    drop["status"], drop["note"] = "expired", note
    workflow.log(rescue, event, drop=drop["drop_id"], reason="window closed")
    workflow.close_if_done(rescue)
    get_store().put_rescue(rescue)


# ---------- pickup ----------
def pickup(rescue_id: str, drop_id: str, body: dict) -> dict:
    return update(rescue_id, lambda r: _pickup(r, drop_id, body))


def _pickup(rescue: dict, drop_id: str, body: dict) -> dict:
    d = _find_drop(rescue, drop_id)
    if d["status"] not in {"dispatched", "needs_volunteer"}:
        raise BadRequest(f"This drop is {d['status'].replace('_', ' ')}, it can't be picked up.")
    if now() >= _first_close(d):
        _expire(rescue, d, "pickup_refused", "Not picked up before the safety window closed. Do not collect this food.")
        raise BadRequest("The safety window has closed. Do not collect this food.")
    food_ok = body.get("food_ok") is True
    if food_ok and not can_deliver(iso(_first_close(d)), now() + timedelta(minutes=d["drive_min"])):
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
             "food_ok": food_ok, "temp_c": temp}
    rescue["pickups"].append(entry)
    if food_ok:
        d["status"], d["picked_up_at"] = "picked_up", entry["at"]
    else:
        d["status"] = "rejected_at_pickup"
        d["note"] = "Volunteer did not accept the food at pickup (looked, smelled or felt unsafe)."
        workflow.close_if_done(rescue)
    workflow.log(rescue, "pickup", drop=drop_id, ok=food_ok)
    return rescue


# ---------- delivery ----------
def deliver(rescue_id: str, drop_id: str, body: dict) -> dict:
    rescue = update(rescue_id, lambda r: _deliver(r, drop_id, body))
    get_store().put_donation(donation_record(rescue, _find_drop(rescue, drop_id)))
    return rescue


def _deliver(rescue: dict, drop_id: str, body: dict) -> dict:
    d = _find_drop(rescue, drop_id)
    if d["status"] != "picked_up":
        raise BadRequest("Mark it picked up first.")
    if now() > _first_close(d):
        _expire(rescue, d, "delivery_refused", "Arrived after the safety window closed. It must not be served.")
        raise BadRequest("The safety window closed before delivery. Do not serve this food.")
    try:
        served = int(body.get("served", d["servings"]))
    except (TypeError, ValueError, OverflowError):
        raise BadRequest("Servings handed over must be a number.") from None
    if not 0 <= served <= d["servings"]:
        raise BadRequest(f"Servings handed over must be between 0 and {d['servings']}.")
    photo = photos.save(body["photo_b64"], "delivery", body.get("media_type") or "image/jpeg") if body.get("photo_b64") else None
    d["delivered"] = {"at": iso(now()), "served": served, "photo_key": photo}
    d["status"] = "delivered"
    workflow.log(rescue, "delivered", drop=drop_id, served=served)
    workflow.close_if_done(rescue)
    return rescue


def donation_record(rescue: dict, drop: dict) -> dict:
    """The FSSAI Schedule 2 log entry for one delivered drop, kept as its own item."""
    one = dict(rescue, drops=[drop])
    return {"id": f"{rescue['id']}#{drop['drop_id']}", "rescue_id": rescue["id"], "drop_id": drop["drop_id"],
            "recipient_id": drop.get("recipient_id"), "served": drop["delivered"]["served"],
            "delivered_at": drop["delivered"]["at"], "rows": fssai.record(one)}
