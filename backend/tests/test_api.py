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
