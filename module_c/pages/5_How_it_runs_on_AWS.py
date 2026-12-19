import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from module_c import api_client, data_access as da, ui  # noqa: E402

ui.setup("How it runs on AWS", "☁️")

st.markdown("Each AWS service has one job. Region **ap-south-1 (Mumbai)**, all defined in one SAM template (`aws/template.yaml`).")
SERVICES = [
    ("Amazon S3", "Holds every pipeline output (versioned), the single source of truth for API and dashboard"),
    ("AWS Lambda", "Runs the decision, the Peak Relief Simulator and the brief writer"),
    ("Amazon API Gateway", "Public HTTPS API in front of Lambda"),
    ("Amazon Bedrock", "Words tonight's brief in English or Hindi from facts that code computed"),
    ("Amazon Polly", "Reads tonight's brief aloud in Indian English or Hindi (voice Kajal)"),
    ("Bedrock Guardrails", "Blocks accusations of theft or tampering, money promises and personal data"),
    ("Amazon DynamoDB", "Logs every brief: text, source, model, checks, data version"),
    ("Amazon EventBridge", "Writes the brief at 17:30 IST, before the 18:00 peak"),
    ("Amazon EC2", "Hosts this dashboard, no login (CloudFront HTTPS optional)"),
    ("AWS CloudFormation (SAM)", "Creates all of the above with one command"),
    ("AWS Budgets", "Cuts off Bedrock/Polly and stops the server if spending passes the limit"),
]
# Say honestly which parts are running: Bedrock only counts as live when the API reports a model.
_dec = api_client.call("GET", "/decision")[0] if api_client.base_url() else None
_ai_on = bool((_dec or {}).get("model_configured"))
def _status(service: str) -> str:
    if not api_client.base_url():
        return "Not deployed (local mode)"
    if service.startswith(("Amazon Bedrock", "Bedrock Guardrails")):
        return "Live" if _ai_on else "Built, off until AWS enables Bedrock (brief uses the fixed template)"
    return "Live"
st.table({"Service": [s for s, _ in SERVICES], "Its one job": [j for _, j in SERVICES],
          "Status": [_status(s) for s, _ in SERVICES]})

st.graphviz_chart("""
digraph G { rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#f1f5f9", fontname="Helvetica"];
  raw [label="Smart-meter data"]; pipe [label="Pipeline\\nA: clean + segment\\nB: peaks + actions"];
  s3 [label="Amazon S3\\nartifacts", fillcolor="#fde68a"]; api [label="API Gateway + Lambda", fillcolor="#fde68a"];
  br [label="Bedrock + Guardrail", fillcolor="#fde68a"]; ddb [label="DynamoDB\\nbrief log", fillcolor="#fde68a"];
  eb [label="EventBridge\\n17:30 IST", fillcolor="#fde68a"]; ui [label="Dashboard\\nEC2", fillcolor="#fde68a"];
  planner [label="Planner", shape=ellipse, fillcolor="#bbf7d0"];
  raw -> pipe -> s3 -> api; s3 -> ui; eb -> api; api -> br; api -> ddb; ui -> api; ui -> planner; }
""")

st.subheader("Live check")
if api_client.base_url():
    h, ms, err = api_client.call("GET", "/health")
    if h:
        c = st.columns(3)
        c[0].metric("API round trip", f"{ms:.0f} ms")
        fr = h.get("freshness", {})
        c[1].metric("Data age", f"{fr.get('age_days')} days", help=fr.get("reason") or "fresh enough to advise")
        c[2].metric("Data producer", h.get("producer"))
        st.caption(f"S3 object last modified {h.get('s3_last_modified')} · API `{api_client.base_url()}`")
    else:
        st.error(f"API unreachable: {err}")
else:
    st.info("Running locally: set GRID_DNA_API_URL to the deployed API to see live AWS status.")
st.caption(f"Region: {os.environ.get('GRID_DNA_AWS_REGION', 'local')}")
