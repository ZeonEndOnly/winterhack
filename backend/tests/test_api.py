import json

import pytest


@pytest.fixture()
def call(tmp_path, monkeypatch):
    monkeypatch.setenv("SURPLUS_LOCAL_DB", str(tmp_path / "db.json"))
    monkeypatch.setenv("SURPLUS_LOCAL_PHOTOS", str(tmp_path / "photos"))
    monkeypatch.setenv("SURPLUS_FAKE_NOW", "2026-12-19T23:40:00+05:30")
    monkeypatch.setenv("SURPLUS_FAKE_MIN_C", "9")
    from surplus import store
    monkeypatch.setattr(store, "_store", None)
    from surplus.api import handler

    def _call(method, path, body=None):
        r = handler({"requestContext": {"http": {"method": method}}, "rawPath": path,
                     "body": json.dumps(body) if body is not None else ""})
        ct = r["headers"]["content-type"]
        return r["statusCode"], json.loads(r["body"]) if ct.startswith("application/json") else r["body"]
    return _call


VENUE = {"name": "Hall (mock)", "address": "Benz Circle", "lat": 16.4970, "lon": 80.6560}
DISHES = [{"name": "Veg Biryani", "veg": True, "servings": 120, "cooked_at": "2026-12-19T21:00:00+05:30",
           "kept_hot": True, "off_heat_at": "2026-12-19T23:20:00+05:30"},
          {"name": "Raita", "veg": True, "servings": 30, "cooked_at": "2026-12-19T20:00:00+05:30"}]


def test_full_rescue_flow(call):
    c, r = call("POST", "/api/rescues", {"donor": {"name": "Ramesh"}, "venue": VENUE, "dishes": DISHES})
    assert c == 201 and r["status"] == "dispatched"
    assert any(u["dish"] == "Raita" for u in r["unplaced"])           # window closed: blocked by the rule
    d = next(x for x in r["drops"] if x["status"] == "dispatched")
    c, r = call("POST", f"/api/rescues/{r['id']}/drops/{d['drop_id']}/pickup", {"food_ok": True, "temp_c": 62})
    assert c == 200
    c, r = call("POST", f"/api/rescues/{r['id']}/drops/{d['drop_id']}/deliver", {"served": d["servings"]})
    assert c == 200
    c, imp = call("GET", "/api/impact")
    assert imp["meals_served"] == d["servings"]
    c, pdf = call("GET", f"/api/rescues/{r['id']}/fssai.pdf")
    assert c == 200 and pdf.startswith("JVBER")          # base64 of %PDF
    from surplus.store import get_store
    [don] = get_store().donations()                      # FSSAI log entry kept as its own item
    assert don["id"] == f"{r['id']}#{d['drop_id']}" and don["served"] == d["servings"]
    assert don["rows"] and all(row["Food distribution organisation"] == d["recipient"] for row in don["rows"])


def test_rejected_at_pickup_is_never_delivered(call):
    c, r = call("POST", "/api/rescues", {"donor": {"name": "X"}, "venue": VENUE, "dishes": DISHES[:1]})
    d = r["drops"][0]
    c, r = call("POST", f"/api/rescues/{r['id']}/drops/{d['drop_id']}/pickup", {"food_ok": False})
    assert r["drops"][0]["status"] == "rejected_at_pickup"
    c, e = call("POST", f"/api/rescues/{r['id']}/drops/{d['drop_id']}/deliver", {"served": 1})
    assert c == 400


def test_everything_closed_is_blocked(call):
    c, r = call("POST", "/api/rescues", {"donor": {"name": "X"}, "venue": VENUE, "dishes": DISHES[1:]})
    assert r["status"] == "blocked" and not r.get("drops")


def test_recheck_expires_unpicked_drops(call, monkeypatch):
    c, r = call("POST", "/api/rescues", {"donor": {"name": "X"}, "venue": VENUE, "dishes": DISHES[:1]})
    monkeypatch.setenv("SURPLUS_FAKE_NOW", "2026-12-20T01:19:00+05:30")
    c, r = call("POST", f"/api/rescues/{r['id']}/recheck", {})
    assert all(d["status"] == "expired" for d in r["drops"])


@pytest.mark.parametrize("bad,msg", [
    ({"dishes": []}, "at least one dish"),
    ({"dishes": [{"name": "A", "servings": 0, "cooked_at": "2026-12-19T22:00:00+05:30"}]}, "between 1 and 1500"),
    ({"dishes": [{"name": "A", "servings": 5, "cooked_at": "2026-12-20T05:00:00+05:30"}]}, "future"),
    ({"dishes": [{"name": "A", "servings": 5}]}, "cooked"),
])
def test_validation(call, bad, msg):
    c, e = call("POST", "/api/rescues", {"venue": VENUE, **bad})
    assert c == 400 and msg in e["error"]


def test_serves_web_and_blocks_traversal(call):
    assert call("GET", "/")[0] == 200
    assert call("GET", "/../backend/surplus/api.py")[0] == 404


def test_bootstrap_says_what_is_on(call):
    c, b = call("GET", "/api/bootstrap")
    assert c == 200 and b["features"]["workflow"] == "local" and len(b["recipients"]) == 10


def test_step_function_entry_points_match_local_run(call):
    """The Step Functions path (one Lambda call per step) gives the same drops as the local run."""
    import copy
    from surplus import workflow
    from surplus.api import _clean_dishes, _clean_venue, handler
    from surplus.store import get_store
    posted = {"id": "SS-STEP01", "created_at": "2026-12-19T23:40:00+05:30", "status": "posted",
              "donor": {"name": "X"}, "venue": _clean_venue(VENUE), "dishes": _clean_dishes(DISHES),
              "pickups": [], "timeline": []}
    expected = workflow.run_all(copy.deepcopy(posted))         # local run, not saved
    get_store().put_rescue(posted)
    for step in ("triage", "match", "dispatch", "notify", "schedule_recheck"):
        out = handler({"step": step, "rescue_id": "SS-STEP01"})
        assert out["rescue_id"] == "SS-STEP01"
    got = get_store().get_rescue("SS-STEP01")
    key = lambda r: [(d["recipient_id"], d["servings"], d.get("volunteer_id"), d["status"]) for d in r["drops"]]
    assert got["drops"] and key(got) == key(expected) and got["unplaced"] == expected["unplaced"]


def test_pickup_after_window_is_refused_and_remembered(call, monkeypatch):
    c, r = call("POST", "/api/rescues", {"donor": {"name": "X"}, "venue": VENUE, "dishes": DISHES[:1]})
    d = r["drops"][0]
    monkeypatch.setenv("SURPLUS_FAKE_NOW", "2026-12-20T01:30:00+05:30")      # biryani window closed at 01:20
    c, e = call("POST", f"/api/rescues/{r['id']}/drops/{d['drop_id']}/pickup", {"food_ok": True})
    assert c == 400 and "closed" in e["error"]
    c, r2 = call("GET", f"/api/rescues/{r['id']}")
    assert r2["drops"][0]["status"] == "expired"


def test_bad_inputs_are_400_not_500(call):
    c, r = call("POST", "/api/rescues", {"donor": {"name": "X"}, "venue": VENUE, "dishes": DISHES[:1]})
    d = r["drops"][0]
    c, e = call("POST", f"/api/rescues/{r['id']}/drops/{d['drop_id']}/pickup", {"food_ok": True, "temp_c": "hot"})
    assert c == 400 and "temperature" in e["error"]
    c, e = call("POST", "/api/estimate", {"image_b64": "not base64!!"})
    assert c == 400


def test_every_drop_gets_its_own_recheck_time():
    from surplus import workflow
    r = {"id": "SS-T", "drops": [
        {"drop_id": "D1", "items": [{"closes_at": "2026-12-20T01:00:00+05:30"}]},
        {"drop_id": "D2", "items": [{"closes_at": "2026-12-20T03:00:00+05:30"}]}]}
    import os
    os.environ["SURPLUS_FAKE_NOW"] = "2026-12-19T23:40:00+05:30"
    try:
        out = workflow.step_schedule_recheck(r)
    finally:
        del os.environ["SURPLUS_FAKE_NOW"]
    assert out["recheck_at"].startswith("2026-12-20T00:55")


def test_dynamo_store_roundtrip(monkeypatch):
    moto = pytest.importorskip("moto")
    import boto3
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "x")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "x")
    with moto.mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="t", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}])
        from surplus.store import DynamoStore
        s = DynamoStore("t")
        s.seed()
        assert len(s.recipients()) == 10 and len(s.volunteers()) == 5
        s.put_rescue({"id": "SS-1", "created_at": "2026-12-19T23:00:00+05:30", "x": 1.5})
        assert s.get_rescue("SS-1")["x"] == 1.5 and len(s.list_rescues()) == 1
        s.put_donation({"id": "SS-1#D1", "delivered_at": "2026-12-20T00:30:00+05:30", "rows": []})
        assert [x["id"] for x in s.donations()] == ["SS-1#D1"]
        s.reset()
        assert s.list_rescues() == [] and s.donations() == [] and len(s.recipients()) == 10


def test_meat_is_never_sent_as_veg_and_type_is_required(call):
    dish = {"name": "Chicken Biryani", "veg": True, "servings": 45, "cooked_at": "2026-12-19T23:20:00+05:30"}
    c, r = call("POST", "/api/rescues", {"donor": {"name": "X"}, "venue": VENUE, "dishes": [dish]})
    assert c == 201 and r["dishes"][0]["veg"] is False
    seed = {x["id"]: x for x in call("GET", "/api/bootstrap")[1]["recipients"]}
    assert all(seed[d["recipient_id"]]["accepts_nonveg"] for d in r["drops"])
    c, e = call("POST", "/api/rescues", {"venue": VENUE, "dishes": [{k: v for k, v in dish.items() if k != "veg"}]})
    assert c == 400 and "veg or non-veg" in e["error"]


def test_late_delivery_is_refused(call, monkeypatch):
    c, r = call("POST", "/api/rescues", {"donor": {"name": "X"}, "venue": VENUE, "dishes": DISHES[:1]})
    d = r["drops"][0]
    call("POST", f"/api/rescues/{r['id']}/drops/{d['drop_id']}/pickup", {"food_ok": True})
    monkeypatch.setenv("SURPLUS_FAKE_NOW", "2026-12-20T05:00:00+05:30")
    c, e = call("POST", f"/api/rescues/{r['id']}/drops/{d['drop_id']}/deliver", {"served": 10})
    assert c == 400
    c, r2 = call("GET", f"/api/rescues/{r['id']}")
    assert r2["drops"][0]["status"] == "expired" and "delivered" not in r2["drops"][0]


def test_pickup_too_close_to_the_limit_is_refused(call, monkeypatch):
    c, r = call("POST", "/api/rescues", {"donor": {"name": "X"}, "venue": VENUE, "dishes": DISHES[:1]})
    d = r["drops"][0]
    monkeypatch.setenv("SURPLUS_FAKE_NOW", "2026-12-20T01:10:00+05:30")      # closes 01:20, margin 15 min
    c, e = call("POST", f"/api/rescues/{r['id']}/drops/{d['drop_id']}/pickup", {"food_ok": True})
    assert c == 400 and "Not enough time" in e["error"]
