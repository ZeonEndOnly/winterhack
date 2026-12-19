from datetime import datetime, timedelta

import pytest

from brief.facts import build_facts
from brief.verify import check
from brief.writer import template_brief, write_brief


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    import sys
    from contracts.make_mock_artifacts import make
    from module_b import run_b
    d = tmp_path_factory.mktemp("art")
    make(d, 60, 2)
    old = sys.argv
    sys.argv = ["run_b", "--artifacts", str(d)]
    run_b.main()
    sys.argv = old
    return build_facts(d)


class FakeBedrock:
    def __init__(self, text, stop="end_turn"):
        self.text, self.stop, self.calls = text, stop, []

    def converse(self, **kw):
        self.calls.append(kw)
        return {"output": {"message": {"content": [{"text": self.text}]}}, "stopReason": self.stop, "usage": {}}


def test_template_passes_own_check(facts):
    assert check(template_brief(facts), facts) == []
    assert check(template_brief(facts, "hi"), facts) == []


def test_good_bedrock_text_accepted(facts):
    txt = (f"Approach {facts['segment_label']} first. They use {facts['segment_peak_share_pct']:.0f}% of peak energy "
           f"between {facts['system_peak_start']} and {facts['system_peak_end']}. A {facts['shift_pct']}% shift could cut "
           f"about {facts['peak_cut_kw']} kW. Scenario estimate only.")
    fb = FakeBedrock(txt)
    r = write_brief(facts, client=fb, model_id="m", guardrail_id="g", guardrail_version="1")
    assert r["source"] == "bedrock" and r["text"] == txt
    assert fb.calls[0]["guardrailConfig"]["guardrailIdentifier"] == "g"


def test_invented_number_rejected(facts):
    r = write_brief(facts, client=FakeBedrock("Cut the peak by 999.9 kW tonight at 19:45."), model_id="m")
    assert r["source"] == "template_after_check" and len(r["problems"]) == 2
    assert r["text"] == template_brief(facts)


def test_accusation_rejected(facts):
    r = write_brief(facts, client=FakeBedrock("Some meters show theft."), model_id="m")
    assert r["source"] == "template_after_check"


def test_guardrail_intervention_falls_back(facts):
    r = write_brief(facts, client=FakeBedrock("blocked", stop="guardrail_intervened"), model_id="m", guardrail_id="g")
    assert r["source"] == "template_after_guardrail"


def test_bedrock_error_falls_back(facts):
    class Boom:
        def converse(self, **kw):
            raise RuntimeError("AccessDenied")
    assert write_brief(facts, client=Boom(), model_id="m")["source"] == "template_after_error"


def test_stale_data_refused(facts):
    later = datetime.fromisoformat(facts["built_at"]) + timedelta(days=30)
    r = write_brief(facts, client=FakeBedrock("x"), model_id="m", now=later, max_age_days=7)
    assert r["source"] == "refused_stale" and "too old" in r["text"]


def test_mock_is_labelled(facts):
    assert write_brief(facts)["demo_data"] is True


def test_built_age_across_time_zones():
    from datetime import datetime, timezone
    from brief.facts import built_age
    # built at 10:30 IST (written with zone), read on a UTC server at 05:00 UTC = same instant
    now_utc = datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc)
    assert built_age("2026-12-19T10:30:00+05:30", now_utc).total_seconds() == 0
    # naive timestamps are taken as IST, and an age is never negative
    assert built_age("2026-12-19T10:30:00", now_utc).total_seconds() == 0
    assert built_age("2026-12-18T10:00:00", now_utc).days == 1


def test_review_count_ignores_data_gaps():
    import pandas as pd
    from brief.facts import meters_to_review
    an = pd.DataFrame({"meter_id": ["a", "b", "c", "d"], "score": [1.0, 0.9, 0.3, 1.0],
                       "flag_type": ["missing_block", "sustained_night_load", "sudden_decrease", "unusual_profile"]})
    assert meters_to_review(an) == 2
