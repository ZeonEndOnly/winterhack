# GRID DNA: the evening peak, decided before it starts

> **It's 5:30 PM on a December evening in India.** Geysers and room heaters are about to come on with the lights.
> The distribution company's demand planner *(persona: Priya, demand-side planner at a city discom)* has thirty
> minutes and one question: **which consumers do I ask to shift load tonight, and how much would it help?**

GRID DNA answers that with one card: *approach this segment first; they use X% of peak energy; a 10% shift would cut
the system peak by about Y kW*. Every number comes from code. Amazon Bedrock only puts it into words (English or
Hindi), a Bedrock Guardrail blocks accusations and personal data, and a checker rejects any number that is not in the
facts. If the data is more than 7 days old, it refuses to advise.

**Live demo:** http://ec2-13-204-83-111.ap-south-1.compute.amazonaws.com (no login) · **API:** https://3yzrjf9o9a.execute-api.ap-south-1.amazonaws.com/health · **Video:** `<YouTube link>`

**Data:** public smart-meter readings from 73 homes in Mathura and Bareilly, Uttar Pradesh, Jan-Feb 2021 (CEEW, [Harvard Dataverse doi:10.7910/DVN/GOCHJH](https://doi.org/10.7910/DVN/GOCHJH), CC0). Historical, not live. Team handover and to-do list: [HANDOVER.md](HANDOVER.md).

## What the planner sees

1. **Tonight's brief** (home page): the decision, its evidence, confidence, data age, and a 🔊 button (Amazon Polly).
2. **Peak Relief Simulator**: drag "share of peak use moved" and "participation"; watch the system peak fall. Energy is
   conserved exactly (moved, not saved), and the same scenario is re-run on AWS Lambda to prove it matches.
3. **Action centre**: recommendations with evidence and assumptions, and meters flagged *for review only*.
4. **Consumer fingerprints** and **Peak intelligence**: how the segments were found and who drives the peak.
5. **How it runs on AWS**: each service and its one job, with a live health check.

## Architecture (ap-south-1, one SAM template)

```mermaid
flowchart LR
  raw[Smart-meter data] --> A[Module A\nclean, flag, features,\nK-Means segments]
  A --> B[Module B\npeaks, PCS, PRPS,\nsimulator, anomalies,\nrecommendations]
  B --> S3[(Amazon S3\nartifacts)]
  S3 --> L[AWS Lambda\n/decision /simulate\n/brief /speak]
  APIGW[API Gateway] --> L
  EB[EventBridge\n17:30 IST] --> L
  L --> BR[Amazon Bedrock\n+ Guardrail]
  L --> P[Amazon Polly]
  L --> D[(DynamoDB\nbrief log)]
  S3 --> UI[Streamlit on EC2]
  UI --> APIGW
  UI --> Planner((Planner))
```

| AWS service | Its one job |
|---|---|
| S3 | Versioned store for every pipeline output; the single source the API and dashboard read |
| Lambda | Decision, simulator and brief writer (pure Python, no heavy dependencies) |
| API Gateway (HTTP API) | Public HTTPS API |
| Bedrock | Words the brief from facts that code computed |
| Bedrock Guardrails | Denies theft/tampering accusations and money promises; blocks or masks personal data |
| Polly | Reads the brief aloud in Indian English or Hindi (neural voice Kajal) |
| DynamoDB | Logs every brief: text, source (Bedrock or template), model, checks, data version |
| EventBridge | Writes tonight's brief at 17:30 IST, before the 18:00 peak, without anyone asking |
| EC2 | Hosts the dashboard with no login (plain http today; CloudFront HTTPS is in the template, switched on with one flag once AWS verifies the account) |
| CloudFormation (SAM) | Creates all of it with one command |
| AWS Budgets | Emails at 20%/60% of a usage budget; at 100%, or at the first cent charged after credits, cuts off Bedrock/Polly and stops the server |

## Code decides, AI only words

```
facts (pandas, tested) ─► stale? ──yes──► "No advice tonight: data too old"
                           │no
                           ▼
              Bedrock Converse + Guardrail ──blocked──► fixed template
                           │
                           ▼
              number/time/word checker ──fails──► fixed template (and the rejected draft is logged)
                           │passes
                           ▼
                     brief shown + stored in DynamoDB
```

The UI always says which path produced the text.

## Run it

```bash
pip install -r requirements.txt
python run_pipeline.py --mock          # mock data, opens the dashboard (no AWS, no raw data)
python run_pipeline.py --fake-raw      # messy synthetic raw data -> Module A -> Module B -> dashboard
python data_sources/ceew_dataverse.py  # download the public CEEW smart-meter data into data/ (about 220 MB)
python run_pipeline.py                 # real tables in data/
python aws/local_api.py                # replay the Lambda API locally; then set GRID_DNA_API_URL=http://localhost:8787
pytest                                 # 108 tests
```

### Deploy to AWS (needs only the AWS CLI and Python)

```bash
aws configure                                   # region ap-south-1
python data_sources/ceew_dataverse.py && python run_pipeline.py --no-app   # public data run
python aws/deploy.py --model-id <bedrock model id> --alert-email you@example.com --usage-budget 15
python aws/deploy.py --data-only                # after a new pipeline run
python aws/deploy.py --destroy                  # tear everything down
```

## Repository map

| Folder | What |
|---|---|
| `contracts/` | The interface between modules: config, schemas, validator, mock generator ([CONTRACT.md](contracts/CONTRACT.md)) |
| `module_a/` | Raw data → clean intervals with quality flags (never deletes or zero-fills), features, segments. Raw column names mapped in `raw_columns.yaml` |
| `module_b/` | Peak windows, Peak Contribution Share, Peak Relief Potential Score, `simulate()`, anomaly screens, recommendations |
| `module_c/` | Streamlit dashboard, one data-access layer, every page survives a missing file |
| `brief/` | Facts, Bedrock writer, number checker |
| `aws/` | SAM template, Lambda code, deploy script, local API, AWS tests |
| `docs/` | Write-up, video script, AI tools used |

## Cost guard (built for a credits-only account)

* Real-time caps: API Gateway throttling (briefs and speech about one every 5 s, everything else 5/s); the speech route only reads the stored brief, never caller text.
* Backstop: two AWS Budgets. One tracks usage *before* credits (default $15/month); the other trips at the first cent of real money *after* credits. Either one automatically attaches a deny-Bedrock/Polly policy to the Lambda and stops the EC2 server, and emails you. Billing data lags by hours, which is why the real-time caps come first.
* Cheapest sensible sizes: t3.small (free-tier eligible on this account), arm64 Lambda, on-demand DynamoDB, CloudFront optional (`--no-cdn`).

## Honesty built in

* Sources and data age on every page; mock data is labelled in red.
* Peak Contribution Share is an energy share, not a causal claim.
* Every scenario says "Scenario estimate, not verified savings". No rupee figure without tariff data.
* Anomalies are screens marked "requires review"; code and Guardrail both stop the word "theft".
* Meter IDs stay masked. Raw data and artifacts are never committed.

## Built vs planned

| Item | Status |
|---|---|
| Contract, validator, mock generator | Built, tested |
| Module A (cleaning, features, segmentation) | Built, tested. Runs on public CEEW smart-meter data (73 homes, Jan-Feb 2021). The hackathon's own tables were never made available to us |
| Module B (peaks, PCS, PRPS, simulator, anomalies, recommendations) | Built, tested |
| Dashboard (6 pages) + one-command pipeline | Built, tested |
| Brief: Bedrock + Guardrail + number checker + stale refusal | Built, tested with a stubbed Bedrock. **Live deploy uses the fixed template**: this new AWS account is not yet allowed to call Bedrock models (Support case open) |
| Lambda API, Polly, DynamoDB log, EventBridge schedule, budgets, SAM template | Built, tested, **deployed in ap-south-1** (19 Dec 2026) |
| CloudFront HTTPS in front of the dashboard | In the template, off until AWS verifies the account |
| Live URL, video, Builder Center blog | Pending |

## Credits

Built during Winter Hacks 2026 (17-20 Dec 2026). AI tools used are listed in [docs/AI_TOOLS.md](docs/AI_TOOLS.md).
Open-source libraries: pandas, NumPy, PyArrow, scikit-learn, Streamlit, Plotly, PyYAML, boto3 (all under their own licences).
