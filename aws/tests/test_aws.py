import importlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "aws" / "lambda_src"))

import sim_core  # noqa: E402
from module_b.simulator import simulate as ref_simulate  # noqa: E402


@pytest.mark.parametrize("seed", range(25))
def test_sim_core_matches_module_b(seed):
    rng = np.random.default_rng(seed)
    kw = list(rng.gamma(2, 2, 96))
    if seed % 5 == 0:
        kw[rng.integers(0, 96)] = None
    peaks = [("18:00", "22:00"), ("17:30", "21:30"), ("22:00", "02:00")]
    dests = [("10:00", "16:00"), ("23:00", "05:00"), ("12:00", "14:00")]
    pk, ds = peaks[seed % 3], dests[(seed // 3) % 3]
    pct, part = float(rng.uniform(0, 40)), float(rng.uniform(0.2, 1))
    a = sim_core.simulate(kw, pk, ds, pct, part)
    b = ref_simulate(pd.DataFrame({"slot": range(96), "kw": [np.nan if v is None else v for v in kw]}), pk, ds, pct, part)
    assert np.allclose(a["scenario"], b.scenario.kw)
    assert a["peak_reduction_kw"] == pytest.approx(b.peak_reduction_kw)
    assert a["energy_shifted_kwh"] == pytest.approx(b.energy_shifted_kwh)
    assert a["caveats"] == b.caveats
    assert abs(sum(a["baseline"]) - sum(a["scenario"])) < 1e-6


@pytest.fixture
def lambda_env(tmp_path, monkeypatch):
    moto = pytest.importorskip("moto")
    import boto3
    from contracts.make_mock_artifacts import make
    from module_b import run_b
    from aws.export_bundle import build
    art = tmp_path / "art"
    make(art, 60, 4)
    monkeypatch.setattr(sys, "argv", ["run_b", "--artifacts", str(art)])
    run_b.main()
    bundle = build(art)
    monkeypatch.delenv("LOCAL_BUNDLE", raising=False)
    for k, v in {"AWS_DEFAULT_REGION": "ap-south-1", "AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "x",
                 "ARTIFACTS_BUCKET": "grid-dna-test", "BRIEFS_TABLE": "t", "BEDROCK_MODEL_ID": "m", "GUARDRAIL_ID": "g",
                 "GUARDRAIL_VERSION": "1"}.items():
        monkeypatch.setenv(k, v)
    with moto.mock_aws():
        s3 = boto3.client("s3", region_name="ap-south-1")
        s3.create_bucket(Bucket="grid-dna-test", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        s3.put_object(Bucket="grid-dna-test", Key="artifacts/api_bundle.json", Body=json.dumps(bundle))
        boto3.resource("dynamodb", region_name="ap-south-1").create_table(
            TableName="t", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST")
        app = importlib.reload(importlib.import_module("app"))
        f = bundle["facts"]

        class FakeBedrock:
            def converse(self, **kw):
                return {"output": {"message": {"content": [{"text": f"Approach {f['segment_label']} first; "
                        f"they use {f['segment_peak_share_pct']:.0f}% of peak energy. Scenario estimate."}]}},
                        "stopReason": "end_turn", "usage": {}}
        app._bedrock = FakeBedrock()
        yield app


def ev(method, path, body=None):
    return {"rawPath": path, "requestContext": {"http": {"method": method}, "stage": "$default"},
            "body": json.dumps(body) if body is not None else None}


def test_routes(lambda_env):
    app = lambda_env
    h = app.handler(ev("GET", "/health"), None)
    assert h["statusCode"] == 200 and json.loads(h["body"])["producer"] == "mock"
    s = json.loads(app.handler(ev("POST", "/simulate", {"group": "seg_0", "shift_pct": 10}), None)["body"])
    assert s["system_peak_cut_kw"] > 0 and "Scenario estimate, not verified savings" in s["caveats"]
    b = json.loads(app.handler(ev("POST", "/brief", {"lang": "en"}), None)["body"])
    assert b["source"] == "bedrock" and b["verified"]
    d = json.loads(app.handler(ev("GET", "/decision"), None)["body"])
    assert d["latest_brief"]["text"] == b["text"]
    assert app.handler(ev("POST", "/simulate", {"group": "nope"}), None)["statusCode"] == 400
    assert app.handler(ev("GET", "/nope"), None)["statusCode"] == 404


def test_schedule_writes_both_languages(lambda_env):
    out = lambda_env.handler({"source": "aws.events"}, None)
    assert len(out["briefs"]) == 2


def test_speak_uses_polly(lambda_env):
    import io

    class FakePolly:
        def synthesize_speech(self, **kw):
            assert kw["VoiceId"] == "Kajal" and kw["LanguageCode"] == "hi-IN" and kw["Engine"] == "neural"
            return {"AudioStream": io.BytesIO(b"ID3fake")}
    lambda_env._polly = FakePolly()
    r = json.loads(lambda_env.handler(ev("POST", "/speak", {"lang": "hi"}), None)["body"])
    assert r["mp3_base64"]
