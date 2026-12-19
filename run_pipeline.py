"""End-to-end pipeline: Module A -> validate -> Module B -> validate -> launch the dashboard.

  python run_pipeline.py            # real data in data/
  python run_pipeline.py --mock     # mock artifacts, no raw data needed
  python run_pipeline.py --fake-raw # generate synthetic raw data in data/ first, then run A and B
  add --no-app to stop before launching Streamlit
  deploy to AWS afterwards with: python aws/deploy.py --model-id <bedrock model id>
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable


def step(name: str, cmd: list[str]) -> None:
    t = time.time()
    print(f"\n=== {name} ===")
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        print(f"FAILED at: {name}")
        sys.exit(r.returncode)
    print(f"--- {name} ok ({time.time() - t:.1f}s)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--fake-raw", action="store_true")
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--artifacts", default=str(ROOT / "artifacts"))
    ap.add_argument("--no-app", action="store_true")
    a = ap.parse_args()
    art = a.artifacts
    if a.mock:
        step("Mock artifacts", [PY, "contracts/make_mock_artifacts.py", "--out", art])
        step("Validate all", [PY, "contracts/validate.py", art])
    else:
        if a.fake_raw:
            step("Synthetic raw data", [PY, "module_a/make_fake_raw.py", "--out", a.data, "--meters", "120"])
        step("Module A", [PY, "module_a/run_a.py", "--data", a.data, "--artifacts", art])
        step("Validate A", [PY, "contracts/validate.py", art, "--only", "a"])
        step("Module B", [PY, "module_b/run_b.py", "--artifacts", art])
        step("Validate all", [PY, "contracts/validate.py", art])
    step("API bundle (for AWS Lambda / local API)", [PY, "aws/export_bundle.py", "--artifacts", art])
    if a.no_app:
        print("\nPipeline finished. Start the app with: streamlit run module_c/streamlit_app.py")
        return
    import os
    env = {**os.environ, "GRID_DNA_ARTIFACTS": str(Path(art).resolve())}
    subprocess.run([PY, "-m", "streamlit", "run", "module_c/streamlit_app.py"], cwd=ROOT, env=env)


if __name__ == "__main__":
    main()
