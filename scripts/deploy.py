"""Deploy Shaadi Surplus to AWS with only the AWS CLI and Python (no SAM CLI, no Docker).

  cp .env.example .env                        # then fill in your AWS CLI profile and alert email
  python scripts/deploy.py                    # build, package, deploy, load recipients and volunteers
  python scripts/deploy.py --reset-demo       # clear all rescues on the live app
  python scripts/deploy.py --destroy          # delete everything (asks first)

Settings come from .env. Any option given on the command line wins.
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


def read_env(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    pairs = (line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines()
             if "=" in line and not line.lstrip().startswith("#"))
    return {k.strip(): v.strip().strip("\"'") for k, v in pairs}


class Aws:
    def __init__(self, profile: str, region: str):
        self.tail = ["--region", region] + (["--profile", profile] if profile else [])

    def run(self, *args: str, capture: bool = True, check: bool = True) -> subprocess.CompletedProcess:
        print("$ aws", *args[:2])
        r = subprocess.run(["aws", *args, *self.tail], capture_output=capture, text=True)
        if check and r.returncode != 0:
            sys.exit(f"AWS CLI failed:\n{r.stderr or ''}")
        return r

    def outputs(self, stack: str) -> dict[str, str]:
        out = json.loads(self.run("cloudformation", "describe-stacks", "--stack-name", stack).stdout)
        return {o["OutputKey"]: o["OutputValue"] for o in out["Stacks"][0].get("Outputs", [])}

    def invoke(self, function: str, payload: dict) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            reply = Path(tmp) / "reply.json"
            self.run("lambda", "invoke", "--function-name", function, "--cli-binary-format", "raw-in-base64-out",
                     "--payload", json.dumps(payload), str(reply))
            return json.loads(reply.read_text(encoding="utf-8"))


def build_lambda() -> None:
    """build/lambda/surplus = the backend package with web/ and data/ inside it."""
    out = BUILD / "lambda"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(ROOT / "backend" / "surplus", out / "surplus",
                    ignore=shutil.ignore_patterns("__pycache__", "local_server.py"))
    for folder in ("web", "data"):
        shutil.copytree(ROOT / folder, out / "surplus" / folder)


def deploy(aws: Aws, a: argparse.Namespace, bucket: str) -> None:
    if not a.alert_email or a.alert_email.endswith("@example.com"):
        sys.exit("Set ALERT_EMAIL in .env (or pass --alert-email). Budget alerts and pickup notifications go there.")
    build_lambda()
    if aws.run("s3api", "head-bucket", "--bucket", bucket, check=False).returncode != 0:
        aws.run("s3", "mb", f"s3://{bucket}")
    packaged = BUILD / "packaged.yaml"
    aws.run("cloudformation", "package", "--template-file", str(ROOT / "infra" / "template.yaml"),
            "--s3-bucket", bucket, "--output-template-file", str(packaged))
    aws.run("cloudformation", "deploy", "--template-file", str(packaged), "--stack-name", a.stack,
            "--capabilities", "CAPABILITY_IAM", "CAPABILITY_AUTO_EXPAND", "--no-fail-on-empty-changeset",
            "--parameter-overrides", f"AlertEmail={a.alert_email}", f"BedrockVisionModelId={a.vision_model}",
            f"BedrockTextModelId={a.text_model}", f"UseLocationService={'0' if a.no_location else '1'}",
            f"UsageBudgetUSD={a.usage_budget}", capture=False)
    outs = aws.outputs(a.stack)
    seeded = aws.invoke(outs["WorkflowFunctionName"], {"seed": True})
    if not seeded.get("seeded"):
        sys.exit(f"Loading the data failed, so the app is not working yet: {seeded}")
    print(f"Loaded {seeded['recipients']} recipients and {seeded['volunteers']} volunteers.")
    print("\nLive app:", outs["AppUrl"])
    print("First deploy? Confirm the SNS subscription email from AWS, so pickup alerts arrive.")


def destroy(aws: Aws, a: argparse.Namespace, bucket: str) -> None:
    if not a.yes and input(f"This permanently deletes the stack '{a.stack}' and all its data. Type its name to go on: ") != a.stack:
        sys.exit("Nothing was deleted.")
    photos = aws.outputs(a.stack).get("PhotoBucketName")
    if photos:
        aws.run("s3", "rm", f"s3://{photos}", "--recursive", capture=False)
    aws.run("cloudformation", "delete-stack", "--stack-name", a.stack)
    aws.run("cloudformation", "wait", "stack-delete-complete", "--stack-name", a.stack, capture=False)
    aws.run("s3", "rb", f"s3://{bucket}", "--force", capture=False)
    print("Deleted.")


def main() -> None:
    env = read_env(ROOT / ".env")
    ap = argparse.ArgumentParser(description="Deploy Shaadi Surplus to AWS. Settings come from .env.")
    ap.add_argument("--stack", default=env.get("STACK_NAME") or "shaadi-surplus")
    ap.add_argument("--profile", default=env.get("AWS_PROFILE", ""), help="AWS CLI profile")
    ap.add_argument("--region", default=env.get("AWS_REGION") or "ap-south-1")
    ap.add_argument("--alert-email", default=env.get("ALERT_EMAIL", ""))
    ap.add_argument("--vision-model", default=env.get("BEDROCK_VISION_MODEL_ID", ""), help="empty = manual dish entry")
    ap.add_argument("--text-model", default=env.get("BEDROCK_TEXT_MODEL_ID", ""), help="empty = plain template text")
    ap.add_argument("--no-location", action="store_true", help="use a distance estimate instead of Amazon Location")
    ap.add_argument("--usage-budget", default=env.get("USAGE_BUDGET_USD") or "10", help="monthly usage alert, USD")
    ap.add_argument("--reset-demo", action="store_true", help="permanently delete all rescues on the live app")
    ap.add_argument("--destroy", action="store_true", help="permanently delete the whole stack")
    ap.add_argument("--yes", action="store_true", help="with --destroy: don't ask")
    a = ap.parse_args()

    aws = Aws(a.profile, a.region)
    account = json.loads(aws.run("sts", "get-caller-identity").stdout)["Account"]
    bucket = f"{a.stack}-deploy-{account}-{a.region}"
    if a.destroy:
        destroy(aws, a, bucket)
    elif a.reset_demo:
        reply = aws.invoke(aws.outputs(a.stack)["WorkflowFunctionName"], {"reset_demo": True})
        if not reply.get("reset"):
            sys.exit(f"Reset failed: {reply}")
        print("All rescues cleared.")
    else:
        deploy(aws, a, bucket)


if __name__ == "__main__":
    main()
