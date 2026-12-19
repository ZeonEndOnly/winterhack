"""Deploy GRID DNA to AWS (ap-south-1) with only the AWS CLI and Python. Works on Windows, macOS, Linux.

  python aws/deploy.py --model-id <bedrock model or inference profile id>   # full deploy
  python aws/deploy.py --data-only                                          # re-upload artifacts after a new pipeline run
  python aws/deploy.py --destroy                                            # delete the stack (keeps nothing running)

Steps: export api_bundle.json -> build Lambda folder -> zip the app -> `aws cloudformation package/deploy`
(SAM template) -> upload artifacts and app to S3 -> call /health -> print the URLs.
Needs: AWS CLI v2 configured (`aws configure`), artifacts/ produced by run_pipeline.py.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
sys.path.insert(0, str(ROOT))


def aws(*args: str, capture: bool = True, region: str = "ap-south-1") -> str:
    cmd = ["aws", *args, "--region", region]
    print("$ " + " ".join(cmd))
    r = subprocess.run(cmd, capture_output=capture, text=True, shell=sys.platform == "win32")
    if r.returncode != 0:
        print(r.stdout or "", r.stderr or "")
        raise SystemExit(f"AWS CLI failed: {' '.join(args[:3])}")
    return (r.stdout or "").strip()


def build_lambda() -> None:
    out = BUILD / "lambda"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for f in (ROOT / "aws/lambda_src").glob("*.py"):
        shutil.copy(f, out)
    shutil.copytree(ROOT / "brief", out / "brief", ignore=shutil.ignore_patterns("tests", "__pycache__"))
    print(f"Lambda code in {out}")


def zip_app() -> Path:
    z = BUILD / "app.zip"
    skip = {"artifacts", "data", "build", ".git", "__pycache__", ".pytest_cache", ".venv", "tests"}
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(ROOT.rglob("*")):
            rel = p.relative_to(ROOT)
            if p.is_file() and not (set(rel.parts) & skip) and p.suffix != ".pyc":
                zf.write(p, rel.as_posix())
    print(f"App bundle {z} ({z.stat().st_size / 1024:.0f} KB)")
    return z


def outputs(stack: str, region: str) -> dict:
    o = json.loads(aws("cloudformation", "describe-stacks", "--stack-name", stack, "--output", "json", region=region))
    return {x["OutputKey"]: x["OutputValue"] for x in o["Stacks"][0].get("Outputs", [])}


def upload_data(bucket: str, region: str) -> None:
    from aws.export_bundle import build
    art = ROOT / "artifacts"
    if not (art / "manifest.json").exists():
        raise SystemExit("No artifacts/. Run `python run_pipeline.py --no-app` (or --mock) first.")
    (art / "api_bundle.json").write_text(json.dumps(build(art), ensure_ascii=False))
    aws("s3", "sync", str(art), f"s3://{bucket}/artifacts/", "--delete", capture=False, region=region)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stack", default="grid-dna")
    ap.add_argument("--region", default="ap-south-1")
    ap.add_argument("--model-id", default="")
    ap.add_argument("--alert-email", help="email for budget alerts (required for a full deploy)")
    ap.add_argument("--usage-budget", default="15", help="USD of monthly usage before credits at which paid parts switch off")
    ap.add_argument("--no-cdn", action="store_true", help="skip CloudFront (dashboard on plain http)")
    ap.add_argument("--data-only", action="store_true")
    ap.add_argument("--destroy", action="store_true")
    a = ap.parse_args()
    R = a.region

    if a.destroy:
        o = outputs(a.stack, R)
        b = o.get("ArtifactsBucketName")
        if b:
            subprocess.run([sys.executable, "-c", f"import boto3;b=boto3.resource('s3').Bucket('{b}');b.object_versions.delete()"])
        aws("cloudformation", "delete-stack", "--stack-name", a.stack, region=R)
        print("Delete requested. It takes a few minutes (CloudFront is the slow part).")
        return

    if a.data_only:
        upload_data(outputs(a.stack, R)["ArtifactsBucketName"], R)
        print("Artifacts uploaded. The API sees them within a minute; the dashboard within 2 minutes.")
        return

    if not a.alert_email:
        raise SystemExit("--alert-email is required: the stack creates cost budgets that email you and switch paid parts off.")
    account = aws("sts", "get-caller-identity", "--query", "Account", "--output", "text", region=R)
    deploy_bucket = f"grid-dna-deploy-{account}-{R}"
    if subprocess.run(["aws", "s3api", "head-bucket", "--bucket", deploy_bucket, "--region", R],
                      capture_output=True, shell=sys.platform == "win32").returncode != 0:
        aws("s3api", "create-bucket", "--bucket", deploy_bucket,
            "--create-bucket-configuration", f"LocationConstraint={R}", region=R)

    build_lambda()
    app_zip = zip_app()
    packaged = BUILD / "packaged.yaml"
    aws("cloudformation", "package", "--template-file", str(ROOT / "aws/template.yaml"),
        "--s3-bucket", deploy_bucket, "--output-template-file", str(packaged), region=R)
    aws("cloudformation", "deploy", "--template-file", str(packaged), "--stack-name", a.stack,
        "--capabilities", "CAPABILITY_IAM", "CAPABILITY_AUTO_EXPAND",
        "--parameter-overrides", f"BedrockModelId={a.model_id}", f"AlertEmail={a.alert_email}",
        f"UsageBudgetUSD={a.usage_budget}", f"EnableCdn={'false' if a.no_cdn else 'true'}", "--no-fail-on-empty-changeset",
        capture=False, region=R)
    o = outputs(a.stack, R)
    upload_data(o["ArtifactsBucketName"], R)
    aws("s3", "cp", str(app_zip), f"s3://{o['ArtifactsBucketName']}/app/app.zip", capture=False, region=R)

    print("\nChecking the API ...")
    for _ in range(10):
        try:
            with urllib.request.urlopen(o["ApiUrl"] + "/health", timeout=15) as r:
                print("API /health:", r.read().decode()[:300])
                break
        except Exception as e:  # noqa: BLE001
            print("  not ready yet:", e)
            time.sleep(6)
    print("\n=== GRID DNA is deployed ===")
    for k in ("DashboardUrl", "ApiUrl", "BedrockMode", "ArtifactsBucketName", "GuardrailId"):
        print(f"{k:22s} {o.get(k)}")
    print("The dashboard needs 3-5 minutes on first boot (installing Python packages).")


if __name__ == "__main__":
    main()
