"""Deploy Shaadi Surplus to AWS with only the AWS CLI and Python (no SAM CLI, no Docker).

  python scripts/deploy.py --alert-email you@example.com                       # manual dish entry, no AI
  python scripts/deploy.py --alert-email you@example.com --vision-model apac.amazon.nova-lite-v1:0
  python scripts/deploy.py --reset-demo                                         # clear test rescues before recording
  python scripts/deploy.py --destroy                                            # delete everything

Add --profile NAME if your AWS CLI uses a named profile. Region is ap-south-1 (Mumbai).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
REGION = "ap-south-1"


def aws(args: list[str], profile: str | None, capture=True) -> str:
    cmd = ["aws", *args, "--region", REGION] + (["--profile", profile] if profile else [])
    print("$", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=capture, text=True)
    if r.returncode != 0:
        sys.exit(f"AWS CLI failed:\n{r.stderr if capture else ''}")
    return r.stdout if capture else ""


def build_lambda() -> Path:
    out = BUILD / "lambda"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(ROOT / "backend" / "surplus", out / "surplus", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "web", out / "surplus" / "web")
    for f in ("muhurtham.json", "seed_vijayawada.json"):
        shutil.copy(ROOT / "data" / f, out / "surplus" / f)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stack", default="shaadi-surplus")
    ap.add_argument("--profile")
    ap.add_argument("--alert-email")
    ap.add_argument("--vision-model", default="", help="e.g. apac.amazon.nova-lite-v1:0 (empty = manual entry)")
    ap.add_argument("--text-model", default="")
    ap.add_argument("--no-location", action="store_true", help="skip Amazon Location Service (distance estimate)")
    ap.add_argument("--usage-budget", default="10")
    ap.add_argument("--reset-demo", action="store_true", help="delete all rescues on the live app (demo data only)")
    ap.add_argument("--destroy", action="store_true")
    a = ap.parse_args()

    acct = json.loads(aws(["sts", "get-caller-identity"], a.profile))["Account"]
    deploy_bucket = f"{a.stack}-deploy-{acct}-{REGION}"

    if a.destroy:
        out = json.loads(aws(["cloudformation", "describe-stacks", "--stack-name", a.stack], a.profile))
        outs = {o["OutputKey"]: o["OutputValue"] for o in out["Stacks"][0].get("Outputs", [])}
        if outs.get("PhotoBucketName"):
            aws(["s3", "rm", f"s3://{outs['PhotoBucketName']}", "--recursive"], a.profile, capture=False)
        aws(["cloudformation", "delete-stack", "--stack-name", a.stack], a.profile)
        aws(["cloudformation", "wait", "stack-delete-complete", "--stack-name", a.stack], a.profile, capture=False)
        aws(["s3", "rb", f"s3://{deploy_bucket}", "--force"], a.profile, capture=False)
        print("Deleted.")
        return

    if a.reset_demo:
        out = json.loads(aws(["cloudformation", "describe-stacks", "--stack-name", a.stack], a.profile))
        outs = {o["OutputKey"]: o["OutputValue"] for o in out["Stacks"][0]["Outputs"]}
        with tempfile.NamedTemporaryFile("w+", suffix=".json", delete=False) as tf:
            resp = tf.name
        aws(["lambda", "invoke", "--function-name", outs["WorkflowFunctionName"], "--cli-binary-format",
             "raw-in-base64-out", "--payload", json.dumps({"reset_demo": True}), resp], a.profile)
        reset = Path(resp).read_text()
        print("Reset:", reset)
        if "errorMessage" in reset:
            sys.exit("Reset failed.")
        return

    if not a.alert_email:
        sys.exit("--alert-email is required (budget alerts and pickup notifications go there)")
    build_lambda()
    r = subprocess.run(["aws", "s3api", "head-bucket", "--bucket", deploy_bucket, "--region", REGION]
                       + (["--profile", a.profile] if a.profile else []), capture_output=True)
    if r.returncode != 0:
        aws(["s3", "mb", f"s3://{deploy_bucket}"], a.profile)
    packaged = BUILD / "packaged.yaml"
    aws(["cloudformation", "package", "--template-file", str(ROOT / "infra" / "template.yaml"),
         "--s3-bucket", deploy_bucket, "--output-template-file", str(packaged)], a.profile)
    aws(["cloudformation", "deploy", "--template-file", str(packaged), "--stack-name", a.stack,
         "--capabilities", "CAPABILITY_IAM", "CAPABILITY_AUTO_EXPAND", "--no-fail-on-empty-changeset",
         "--parameter-overrides", f"AlertEmail={a.alert_email}", f"BedrockVisionModelId={a.vision_model}",
         f"BedrockTextModelId={a.text_model}", f"UseLocationService={'0' if a.no_location else '1'}",
         f"UsageBudgetUSD={a.usage_budget}"], a.profile, capture=False)
    out = json.loads(aws(["cloudformation", "describe-stacks", "--stack-name", a.stack], a.profile))
    outs = {o["OutputKey"]: o["OutputValue"] for o in out["Stacks"][0]["Outputs"]}
    with tempfile.NamedTemporaryFile("w+", suffix=".json", delete=False) as tf:
        resp = tf.name
    aws(["lambda", "invoke", "--function-name", outs["WorkflowFunctionName"], "--cli-binary-format", "raw-in-base64-out",
         "--payload", json.dumps({"seed": True}), resp], a.profile)
    seeded = Path(resp).read_text()
    print("Seeded:", seeded)
    if "errorMessage" in seeded or '"seeded": true' not in seeded:
        sys.exit("Seeding failed, so the app is not working yet. Fix the error above and deploy again.")
    print("\nLive app:", outs["AppUrl"])
    print("Confirm the SNS subscription email AWS just sent, so pickup alerts arrive.")


if __name__ == "__main__":
    main()
