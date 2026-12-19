"""Each page renders with mock data, and still renders when an artifact is missing."""
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
PAGES = ["module_c/streamlit_app.py"] + sorted(str(p.relative_to(ROOT)) for p in (ROOT / "module_c/pages").glob("*.py"))


@pytest.fixture(scope="module")
def mock_dir(tmp_path_factory):
    from contracts.make_mock_artifacts import make
    d = tmp_path_factory.mktemp("art")
    make(d, 60, 5)
    return d


def _run(page, folder, monkeypatch):
    monkeypatch.setenv("GRID_DNA_ARTIFACTS", str(folder))
    at = AppTest.from_file(str(ROOT / page), default_timeout=60)
    at.run()
    return at


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_with_mock(page, mock_dir, monkeypatch):
    at = _run(page, mock_dir, monkeypatch)
    assert not at.exception, at.exception


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("drop", ["b_pcs.parquet", "a_segment_summary.json", "b_group_curve.parquet", "b_anomalies.parquet",
                                  "b_recommendations.json", "a_segment_profiles.parquet"])
def test_page_survives_missing_artifact(page, drop, mock_dir, tmp_path, monkeypatch):
    d = tmp_path / "art"
    shutil.copytree(mock_dir, d)
    (d / drop).unlink()
    at = _run(page, d, monkeypatch)
    assert not at.exception, at.exception


def test_overview_names_main_peak_driver(mock_dir, monkeypatch):
    at = _run("module_c/streamlit_app.py", mock_dir, monkeypatch)
    assert any("of peak-window energy" in s.value for s in at.success)


@pytest.fixture(scope="module")
def local_api(mock_dir):
    import json
    import threading
    from aws.export_bundle import build
    import sys as _s
    from module_b import run_b
    old = _s.argv
    _s.argv = ["run_b", "--artifacts", str(mock_dir)]
    run_b.main()
    _s.argv = old
    (mock_dir / "api_bundle.json").write_text(json.dumps(build(mock_dir)))
    from aws.local_api import serve
    srv = serve(mock_dir / "api_bundle.json", 8799)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:8799"
    srv.shutdown()


@pytest.mark.parametrize("page", ["module_c/streamlit_app.py", "module_c/pages/3_Peak_Relief_Simulator.py",
                                  "module_c/pages/5_How_it_runs_on_AWS.py"])
def test_pages_with_api(page, mock_dir, local_api, monkeypatch):
    monkeypatch.setenv("GRID_DNA_API_URL", local_api)
    at = _run(page, mock_dir, monkeypatch)
    assert not at.exception, at.exception
    if "Simulator" in page:
        assert any("matches" in s.value for s in at.success)
