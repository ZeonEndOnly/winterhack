import json
import os
from datetime import datetime

import pytest

os.environ.setdefault("SURPLUS_FAKE_MIN_C", "9")

from surplus import fssai, forecast, impact, match, rules  # noqa: E402
from surplus.clock import IST, parse  # noqa: E402

T = datetime(2026, 12, 19, 23, 40, tzinfo=IST)


def test_risk_classes_fail_safe():
    assert rules.risk_class("Chicken Biryani") == "high"
    assert rules.risk_class("Dal Makhani") == "high"          # cream
    assert rules.risk_class("Sambar") == "medium"
    assert rules.risk_class("Butter Naan") == "low"
    assert rules.risk_class("Something new") == "high"         # unknown -> strictest


def test_window_uses_off_heat_time_only_when_kept_hot():
    d = {"name": "Veg Biryani", "cooked_at": "2026-12-19T20:00:00+05:30", "kept_hot": True,
         "off_heat_at": "2026-12-19T23:00:00+05:30"}
    w = rules.window(d, T)
    assert w.closes_at.startswith("2026-12-20T01:00") and w.status == "open"
    w2 = rules.window({**d, "kept_hot": False}, T)
    assert w2.status == "closed" and w2.minutes_left == 0


def test_closing_window_is_not_routable():
    d = {"name": "Raita", "cooked_at": "2026-12-19T21:55:00+05:30"}    # closes 23:55, 15 min left
    t = rules.triage([d], T)[0]
    assert t["window"]["status"] == "closing" and not t["routable"]


def test_can_deliver_needs_margin():
    assert rules.can_deliver("2026-12-20T01:00:00+05:30", parse("2026-12-20T00:45:00+05:30"))
    assert not rules.can_deliver("2026-12-20T01:00:00+05:30", parse("2026-12-20T00:46:00+05:30"))


RECIPIENTS = [
    {"id": "A", "name": "Near veg home", "type": "old_age_home", "lat": 16.50, "lon": 80.66, "capacity": 30, "accepts_nonveg": False, "open": "24h"},
    {"id": "B", "name": "Shelter", "type": "night_shelter", "lat": 16.52, "lon": 80.62, "capacity": 100, "accepts_nonveg": True, "open": "24h"},
    {"id": "C", "name": "Closed kitchen", "type": "ngo_kitchen", "lat": 16.497, "lon": 80.656, "capacity": 500, "accepts_nonveg": True, "open": ["06:00", "21:00"]},
]
VENUE = {"lat": 16.497, "lon": 80.656}


def _dishes():
    return rules.triage([
        {"name": "Chicken Curry", "veg": False, "servings": 50, "cooked_at": "2026-12-19T23:00:00+05:30"},
        {"name": "Veg Pulao", "veg": True, "servings": 60, "cooked_at": "2026-12-19T23:10:00+05:30"},
    ], T)


def test_allocation_respects_veg_capacity_and_hours():
    ranked = match.rank_recipients(VENUE, RECIPIENTS, 10, cold=False, at=T)
    drops, unplaced = match.allocate(_dishes(), ranked)
    by = {d["recipient_id"]: d for d in drops}
    assert "C" not in by                                   # closed at 23:50
    assert all(i["veg"] for i in by.get("A", {"items": []})["items"])   # veg-only home gets no chicken
    assert sum(d["servings"] for d in drops) + sum(u["servings"] for u in unplaced) == 110   # nothing lost
    assert all(d["servings"] <= next(r["capacity"] for r in RECIPIENTS if r["id"] == d["recipient_id"]) for d in drops)


def test_cold_night_puts_shelter_first():
    warm = match.rank_recipients(VENUE, RECIPIENTS[:2], 10, cold=False, at=T)
    cold = match.rank_recipients(VENUE, RECIPIENTS[:2], 10, cold=True, at=T)
    assert warm[0]["recipient"]["id"] == "A" and cold[0]["recipient"]["id"] == "B"


def test_dispatch_needs_vehicle_and_time():
    ranked = match.rank_recipients(VENUE, RECIPIENTS, 5, cold=True, at=T)
    drops, _ = match.allocate(_dishes(), ranked)
    vols = [{"id": "v1", "name": "Bike", "vehicle": "bike", "lat": 16.497, "lon": 80.657},
            {"id": "v2", "name": "Car far away", "vehicle": "car", "lat": 17.4, "lon": 78.4}]
    out = match.dispatch(VENUE, drops, vols, at=T)
    for d in out:
        if d["servings"] > 30:
            assert d["status"] == "needs_volunteer"         # bike too small, car too far
        else:
            assert d["volunteer_id"] == "v1"


def test_fssai_pdf_and_fields():
    rescue = {"id": "SS-TEST", "created_at": "2026-12-19T23:40:00+05:30", "donor": {"name": "Ramesh"},
              "venue": {"name": "Hall", "address": "Benz Circle"}, "pickups": [{"drop_id": "D1", "temp_c": 63}],
              "drops": [{"drop_id": "D1", "recipient": "Shelter", "recipient_id": "B", "servings": 40,
                         "items": [{"dish": "Veg Pulao", "servings": 40, "closes_at": "2026-12-20T01:10:00+05:30"}],
                         "delivered": {"at": "2026-12-20T00:20:00+05:30", "served": 38}}]}
    rows = fssai.record(rescue)
    assert set(fssai.FIELDS) == set(rows[0]) and rows[0]["Food temperature at pickup"] == "63 C"
    pdf = fssai.pdf(rescue)
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")


def test_impact_counts_only_delivered():
    r = [{"drops": [{"recipient_id": "B", "delivered": {"served": 38}}, {"recipient_id": "A"}]}, {"drops": []}]
    t = impact.totals(r)
    assert t["meals_served"] == 38 and t["recipients_reached"] == 1 and t["posts_rescued"] == 1


def test_forecast_after_kharmas_points_to_january():
    from datetime import date
    f = forecast.upcoming([], days=45, today=date(2026, 12, 20))
    assert f["dates"][0] == "2027-01-15" and f["surge_ratio"] is None


def test_estimate_parsing_clamps_and_drops_junk():
    from surplus.estimate import parse_model_json
    d = parse_model_json('ok {"dishes":[{"name":"Veg Biryani","veg":true,"servings_low":40,"servings_high":99999},{"name":""}]}')
    assert len(d) == 1 and d[0]["servings_high"] == 1500 and d[0]["servings_low"] == 40
    assert parse_model_json("no json here") == []


def test_explain_checker_rejects_changed_numbers():
    from surplus.explain import check
    assert check("arrives by 1:20 AM, 45 servings", "45 servings will arrive by 1:20 AM")
    assert not check("arrives by 1:20 AM, 45 servings", "about 50 servings by 1:20 AM")


def test_fssai_splits_served_across_dishes_and_pages_fit():
    items = [{"dish": f"Dish {k}", "servings": 20, "closes_at": "2026-12-20T01:10:00+05:30"} for k in range(9)]
    rescue = {"id": "SS-MULTI", "created_at": "2026-12-19T23:40:00+05:30", "donor": {"name": "Ramesh"},
              "venue": {"name": "Hall"}, "pickups": [],
              "drops": [{"drop_id": "D1", "recipient": "Shelter", "recipient_id": "B", "servings": 180, "items": items,
                         "delivered": {"at": "2026-12-20T00:20:00+05:30", "served": 170}}]}
    rows = fssai.record(rescue)
    got = [int(r["Quantity distributed"].split()[0]) for r in rows]
    assert sum(got) == 170 and max(got) - min(got) <= 10     # shared, not 170 per dish
    pypdf = pytest.importorskip("pypdf")
    import io
    reader = pypdf.PdfReader(io.BytesIO(fssai.pdf(rescue)))
    text = "".join(p.extract_text() for p in reader.pages)
    assert len(reader.pages) >= 2 and all(f"Item {k}:" in text for k in range(1, 10))


def test_milk_sweets_and_meat_snacks_are_high_risk_and_meat_is_never_veg():
    for name in ("Gulab Jamun", "Kaju Barfi", "Lamb Samosa", "Chicken 65"):
        assert rules.risk_class(name) == "high", name
    assert rules.looks_nonveg("Chicken Biryani") and rules.looks_nonveg("Egg curry")
    assert not rules.looks_nonveg("Eggless cake") and not rules.looks_nonveg("Veg Pulao")


def _never_veg(name):
    from surplus.api import _clean_dishes
    [d] = _clean_dishes([{"name": name, "veg": True, "servings": 10, "cooked_at": "2026-12-01T20:00:00+05:30"}])
    assert rules.looks_nonveg(name) and d["veg"] is False


def test_seekh_kabab_is_never_veg():
    _never_veg("Seekh Kabab")


def test_anda_curry_is_never_veg():
    _never_veg("Anda Curry")


def test_murgh_makhani_is_never_veg():
    _never_veg("Murgh Makhani")


def test_gosht_is_never_veg():
    _never_veg("Gosht")


def test_haleem_is_never_veg():
    _never_veg("Haleem")


@pytest.mark.parametrize("name", ["Paneer Pasanda", "Kanda Poha", "Chamcham", "Paneer Butter Masala"])
def test_veg_dishes_with_lookalike_words_stay_veg(name):
    from surplus.api import _clean_dishes
    [d] = _clean_dishes([{"name": name, "veg": True, "servings": 10, "cooked_at": "2026-12-01T20:00:00+05:30"}])
    assert not rules.looks_nonveg(name) and d["veg"] is True
