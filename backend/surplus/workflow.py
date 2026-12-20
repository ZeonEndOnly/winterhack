"""The rescue workflow, one function per step. Step Functions calls them on AWS; `run_all` calls them locally.

posted -> triage -> match -> dispatch -> notify (-> recheck when the first window is about to close)
Then people move it on: picked_up (volunteer safety check) -> delivered (photo, servings) -> receipt.
"""
from __future__ import annotations

import json
import os
from datetime import timedelta

from .core import fssai, match
from .core.clock import iso, now, parse
from .core.rules import triage
from .services import weather
from .store import get_store

ACTIVE = {"dispatched", "needs_volunteer", "picked_up"}


def log(rescue: dict, event: str, **kw):
    rescue.setdefault("timeline", []).append({"at": iso(now()), "event": event, **kw})


def _tonight_load(store, exclude_id: str) -> tuple[dict[str, int], set[str]]:
    """Servings already promised to each recipient tonight, and volunteers already on a run."""
    used, busy = {}, set()
    cutoff = now() - timedelta(hours=12)
    for r in store.list_rescues():
        if r["id"] == exclude_id or parse(r["created_at"]) < cutoff:
            continue
        for dr in r.get("drops", []):
            if dr.get("status") in ACTIVE | {"delivered"}:
                used[dr["recipient_id"]] = used.get(dr["recipient_id"], 0) + dr["servings"]
            if dr.get("status") in ACTIVE and dr.get("volunteer_id"):
                busy.add(dr["volunteer_id"])
    return used, busy


def step_triage(rescue: dict) -> dict:
    rescue["dishes"] = triage(rescue["dishes"])
    ok = [d for d in rescue["dishes"] if d["routable"]]
    rescue["status"] = "triaged" if ok else "blocked"
    log(rescue, "triage", routable=len(ok), blocked=len(rescue["dishes"]) - len(ok))
    if not ok:
        rescue["summary"] = "No dish can be routed safely: every safety window has closed or is about to."
    return rescue


def step_match(rescue: dict) -> dict:
    if rescue["status"] == "blocked":
        return rescue
    store = get_store()
    venue = rescue["venue"]
    cold = weather.cold_night(venue["lat"], venue["lon"])
    rescue["cold_night"] = cold
    used, busy = _tonight_load(store, rescue["id"])
    vols = [v for v in store.volunteers() if v["id"] not in busy]
    lead, _ = match.nearest_volunteer_lead(venue, vols)
    ranked = match.rank_recipients(venue, store.recipients(), lead, cold["cold"])
    rescue["drops"], rescue["unplaced"] = match.allocate(rescue["dishes"], ranked, used)
    rescue["status"] = "matched" if rescue["drops"] else "unmatched"
    log(rescue, "match", drops=len(rescue["drops"]), cold_night=cold["cold"])
    return rescue


def step_dispatch(rescue: dict) -> dict:
    if not rescue.get("drops"):
        return rescue
    store = get_store()
    _, busy = _tonight_load(store, rescue["id"])
    vols = [v for v in store.volunteers() if v["id"] not in busy]
    rescue["drops"] = match.dispatch(rescue["venue"], rescue["drops"], vols)
    rescue["status"] = "dispatched"
    log(rescue, "dispatch", volunteers=[d.get("volunteer") for d in rescue["drops"]])
    total = sum(d["servings"] for d in rescue["drops"])
    rescue["summary"] = (f"{total} servings going to {len(rescue['drops'])} {'place' if len(rescue['drops']) == 1 else 'places'}: "
                         + "; ".join(f"{d['servings']} to {d['recipient']}" for d in rescue["drops"]) + ".")
    return rescue


def step_notify(rescue: dict) -> dict:
    """SNS to the volunteer/NGO topic on AWS; recorded in the timeline either way.

    Sent once, and only when there is food to pick up: not for a blocked post, and not again if the steps are re-run."""
    if any(e["event"] == "notify" for e in rescue.get("timeline", [])):
        return rescue
    msg = rescue.get("summary") or "No place could take this food in time."
    topic = os.environ.get("TOPIC_ARN") if rescue.get("drops") else None
    sent = False
    if topic:
        try:
            import boto3
            boto3.client("sns").publish(TopicArn=topic, Subject="Shaadi Surplus: food to pick up",
                                        Message=msg + f"\nRescue {rescue['id']}")
            sent = True
        except Exception:  # noqa: BLE001
            sent = False
    log(rescue, "notify", channel="sns" if sent else "in-app", message=msg)
    return rescue


def step_schedule_recheck(rescue: dict) -> dict:
    """On AWS: one EventBridge Scheduler job per drop, 5 minutes before that drop's earliest window closes."""
    times = []
    for d in rescue.get("drops", []):
        at = max(min(parse(i["closes_at"]) for i in d["items"]) - timedelta(minutes=5), now() + timedelta(minutes=1))
        times.append((d["drop_id"], at))
    if not times:
        return rescue
    rescue["recheck_at"] = iso(min(t for _, t in times))
    fn, role = os.environ.get("RECHECK_FUNCTION_ARN"), os.environ.get("SCHEDULER_ROLE_ARN")
    if fn and role:
        import boto3
        sch = boto3.client("scheduler")
        for drop_id, at in times:
            try:
                sch.create_schedule(
                    Name=f"recheck-{rescue['id']}-{drop_id}"[:64],
                    ScheduleExpression=f"at({at.strftime('%Y-%m-%dT%H:%M:%S')})",
                    ScheduleExpressionTimezone="Asia/Kolkata", FlexibleTimeWindow={"Mode": "OFF"},
                    ActionAfterCompletion="DELETE",
                    Target={"Arn": fn, "RoleArn": role, "Input": json.dumps({"recheck": rescue["id"]})})
            except Exception as e:  # noqa: BLE001
                log(rescue, "schedule_failed", drop=drop_id, error=type(e).__name__)
    return rescue


def recheck(rescue: dict) -> dict:
    """Window about to close: any drop still not picked up is expired, so nobody carries unsafe food."""
    t = now()
    changed = False
    for d in rescue.get("drops", []):
        if d["status"] in {"dispatched", "needs_volunteer"}:
            first_close = min(parse(i["closes_at"]) for i in d["items"])
            if t >= first_close - timedelta(minutes=5):
                d["status"] = "expired"
                d["note"] = "Not picked up before the safety window closed. Do not collect this food."
                changed = True
    if changed:
        log(rescue, "expired_drops")
        close_if_done(rescue)
    return rescue


def close_if_done(rescue: dict) -> None:
    """A rescue is closed once no drop is still moving; the donor's thank-you line counts delivered servings only."""
    if rescue.get("drops") and all(d["status"] in {"expired", "delivered", "rejected_at_pickup"} for d in rescue["drops"]):
        rescue["status"] = "closed"
        served = sum(d.get("delivered", {}).get("served", 0) for d in rescue["drops"])
        if served:
            rescue["receipt"] = fssai.receipt_line(rescue)


STEPS = {"triage": step_triage, "match": step_match, "dispatch": step_dispatch, "notify": step_notify,
         "schedule_recheck": step_schedule_recheck}


def run_all(rescue: dict) -> dict:
    for name in ("triage", "match", "dispatch", "notify", "schedule_recheck"):
        rescue = STEPS[name](rescue)
    return rescue
