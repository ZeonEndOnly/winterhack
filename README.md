# Shaadi Surplus

**It is 12:40 AM at a wedding hall in Vijayawada. The guests have gone. Ramesh, the caterer, is standing next to 40 kg of biryani, dal and paneer, and the cleaning crew wants the vessels back. If nobody takes the food in the next hour, it goes in the bin. Two kilometres away, a night shelter has 60 people and no dinner.**

Shaadi Surplus gives Ramesh one decision: **"Is this food still safe, and where should it go right now?"** He takes a photo, confirms the dishes, and gets back a countdown per dish, the shelters that can take it, and a volunteer on the way. A hard food-safety rule decides. AI only helps with the typing.

> Ramesh is a persona, not a real person. Recipients and volunteers in the demo are mock data placed in real Vijayawada localities, and are labelled "(mock)" in the app.

Built for **WeMakeDevs x AWS Winter Hacks 2026** (theme: winter and the festive season). India's winter is peak wedding season, weddings end around 11 PM to 1 AM, and that is exactly when night shelters need hot food and volunteers are asleep.

**We are not a new rescue NGO.** Robin Hood Army and No Food Waste supply the people. Shaadi Surplus is the layer they lack: estimate, triage, route and prove, in minutes instead of a helpline call.

---

## What it does (one feature, end to end)

1. **Snap and post (caterer).** Photo of the vessels. If a Bedrock vision model is switched on, it suggests dishes, servings and veg/non-veg. The caterer always confirms or edits. Without a model, the caterer types the dishes; nothing else changes.
2. **Safety triage.** For each dish: when it was cooked, whether it was kept hot, and when it came off the heat. A deterministic rule gives each dish a countdown. Closed dishes are blocked. The AI never overrides this.
3. **Match and dispatch.** Ranks shelters, orphanages, old-age homes and street clusters by veg/non-veg rules, opening hours, remaining capacity and travel time. Food is split across up to 4 places. On a cold night, shelters and street clusters move up. The most urgent drop gets the nearest free volunteer first.
4. **Track and prove.** Picked up (volunteer ticks 3 safety checks, optional temperature, or marks "not safe") → delivered (servings, optional photo). Every rescue produces an **FSSAI Schedule 2 donation record** as a PDF. A "Tonight" view shows meals delivered and the upcoming **muhurtham (auspicious wedding date) surge calendar**.

### Screens

- **Post surplus**: venue, dishes, times, photo. Errors are listed at the top with links to each field.
- **Rescues**: each rescue with per-drop countdowns, Google Maps directions, pickup and deliver dialogs, FSSAI PDF.
- **Tonight**: meals delivered (only delivered drops count), cold-night status with its source, muhurtham dates, recipients table.

---

## Code decides, AI only words

File paths are inside `backend/surplus/`.

| Decision | Who makes it | Where |
| --- | --- | --- |
| Is a dish still safe to route? | Rule: 2 h window for high and medium risk (rice, dairy and milk sweets, meat, egg, gravies), 4 h for low risk (roti, veg fried snacks, sweets without milk); clock starts at off-heat time if kept hot, else at cooking time; arrival must be 15 min before the window closes; under 35 min left counts as "closing" and is not routed; unknown dishes count as high risk | `core/rules.py` |
| Can meat, fish or egg go to a veg-only place? | Never: a dish whose name says chicken, mutton, egg, fish and so on is treated as non-veg even if the form says veg, and every dish must be marked veg or non-veg | `core/rules.py`, `validation.py` |
| Can the volunteer still pick up / deliver? | Pickup is refused unless the food can reach the shelter 15 min before its window closes; delivery after the window closes is refused and the drop is marked expired | `rescues.py` |
| Which places get how much | Scoring code: veg rules, open hours, capacity left tonight, travel minutes, cold-night bonus (25 min) for shelters and street clusters, small-capacity penalty, max 4 drops | `core/match.py` |
| Which volunteer goes | Most urgent drop first, nearest free volunteer whose vehicle fits (bike/scooter 30, auto 80, car 120, van 300 servings) | `core/match.py` |
| Was it safe at pickup | The volunteer, with 3 checks | web app + `rescues.py` |
| What dishes are in the photo | Bedrock vision **suggestion**, clamped (max 12 dishes, 1,500 servings each), always confirmed by the caterer | `services/estimate.py` |
| How the reason is worded | Optional Bedrock reword, rejected if any number differs from the code's text; behind a Bedrock Guardrail that denies "food-safety verdicts" | `services/explain.py`, `infra/template.yaml` |

> The 2-hour rule is the common "cooked food should not sit more than 2 hours at room temperature" guidance. **It still needs sign-off from an NGO partner before we claim it as their rule.**

---

## Architecture on AWS (region ap-south-1, Mumbai)

Full design of the Step Functions workflow and the DynamoDB schema: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```mermaid
flowchart LR
  C[Caterer / volunteer<br/>phone browser] -->|HTTPS| G[API Gateway<br/>HTTP API, throttled]
  G --> A[Lambda: api<br/>serves web app + JSON API]
  A -->|photo| S3[(S3<br/>private, 30-day expiry)]
  A -->|optional| BR[Bedrock vision<br/>+ Guardrail]
  A -->|start_sync_execution| SF{{Step Functions EXPRESS<br/>Triage → Routable? → Match → Dispatch → Notify → ScheduleRecheck}}
  SF --> W[Lambda: workflow]
  W --> DB[(DynamoDB<br/>single table)]
  W --> LOC[Amazon Location<br/>geo-routes]
  W --> SNS[SNS email<br/>volunteer alert]
  W --> EB[EventBridge Scheduler<br/>one-time recheck]
  EB --> W
  W --> OM[Open-Meteo<br/>tonight's min temp]
  BUD[AWS Budgets] -->|email alerts| MAIL[Team inbox]
```

| Service | Job in Shaadi Surplus |
| --- | --- |
| **API Gateway (HTTP API)** | Public entry point. Throttled at 10 requests a second, bursts of 20 |
| **Lambda** (2 functions) | `api`: serves the web app and the JSON API. `workflow`: runs each Step Functions step |
| **Step Functions (EXPRESS)** | Every rescue runs Triage → Routable? → Match → Dispatch → Notify → ScheduleRecheck. Each run can be opened as a graph in the console |
| **DynamoDB** | Rescues, recipients, volunteers (pk/sk single table, on-demand) |
| **S3** | Vessel and delivery photos, private, deleted after 30 days |
| **SNS** | Email to volunteers when a drop is assigned |
| **EventBridge Scheduler** | One one-time timer per drop, 5 minutes before its window closes; expires drops nobody picked up |
| **Amazon Location Service** | Road travel time to each recipient. If it fails, the app uses a labelled estimate (straight line × 1.35 at 22 km/h) |
| **Bedrock** (optional) | Photo → dish suggestion; reword of the "why this place" line. Guardrail attached |
| **AWS Budgets** | Two email alerts: usage over $10 a month (before credits) and any real-money charge over $0.01 |

Why one Lambda serves the web app: one HTTPS address, no public S3 bucket, and nothing else to run.

---

## Run it locally (no AWS needed, about 1 minute)

Needs Python 3.10+. The backend uses the standard library only.

```bash
git clone https://github.com/ZeonEndOnly/winterhack.git
cd winterhack/backend
python -m surplus.local_server        # http://localhost:8000
```

Optional environment variables:

| Variable | What it does |
| --- | --- |
| `HOST`, `PORT` | Where the local server listens (default `127.0.0.1:8000`) |
| `SURPLUS_COLD_NIGHT_C` | Cold-night threshold, default 10 °C |
| `SURPLUS_LOCAL_DB` | Where the local JSON store lives (default `local_db.json`) |
| `SURPLUS_LOCAL_PHOTOS` | Where local photos are saved (default `local_photos/`) |

## Deploy to AWS

Needs Python 3.10+ and AWS CLI v2. Takes about 5 minutes.

```bash
cp .env.example .env                        # fill in your AWS CLI profile and alert email
aws login --profile <your-aws-cli-profile>  # or aws sso login
python scripts/deploy.py
```

The script builds the Lambda bundle, packages the template, deploys the stack, loads the recipients and volunteers, and prints the app URL. Then click "Confirm subscription" in the email from AWS, so pickup alerts arrive.

| Command | What it does |
| --- | --- |
| `python scripts/deploy.py` | Deploy, or update an existing stack |
| `python scripts/deploy.py --reset-demo` | Permanently delete all rescues on the live app |
| `python scripts/deploy.py --destroy` | Permanently delete the whole stack (asks first) |

To switch on the photo estimate, set `BEDROCK_VISION_MODEL_ID` in `.env`, for example `apac.amazon.nova-lite-v1:0`. Your account needs access to that model.

## Security

- **No secrets in this repo.** Your settings live in `.env`, which git ignores; `.env.example` has placeholders only. AWS keys are never stored: the script uses your AWS CLI sign-in, and the Lambdas use IAM roles.
- **Narrow permissions.** Each Lambda role can reach only this app's table, bucket, topic and timers, plus map routes and (for the API) Bedrock models.
- **Photos stay private.** The S3 bucket blocks public access, accepts HTTPS only and deletes photos after 30 days.
- **Public API limits.** 10 requests a second, input checks on every field, strict browser security headers, and no internal details in error messages.
- **Known limit: there is no login yet.** Anyone with the link can post or mark a pickup, so add sign-in (for example Amazon Cognito) before real use.

---

## Repository map

```
backend/surplus/
  api.py             Lambda entry point and routes
  rescues.py         post, pickup, deliver
  workflow.py        the Step Functions steps: triage, match, dispatch, notify, recheck
  validation.py      input checks
  store.py           DynamoDB (or a JSON file locally)
  core/              the decisions: safety rules, matching, FSSAI record, forecast, impact
  services/          outside calls: Amazon Location, Bedrock, S3 photos, Open-Meteo
  local_server.py    run it on a laptop
web/                 index.html, app.js, styles.css, js/ (snow, ice, muggu patterns), fonts/ (no framework, no build step)
data/                recipients and volunteers (mock), muhurtham dates (VedicFeed)
infra/template.yaml  every AWS resource (SAM / CloudFormation)
scripts/deploy.py    build, deploy, reset, destroy
docs/ARCHITECTURE.md workflow and database design
.env.example         settings to fill in
```

---

## Built vs planned (honest)

| Feature | Status |
| --- | --- |
| Post surplus with photo, caterer confirms dishes | **Built** |
| Bedrock photo estimate | **Built, switched off**: Bedrock access isn't enabled on our AWS account yet; manual entry works. The vessel photo is stored only when "Estimate from photo" is pressed, and photos can't be viewed in the app yet |
| "Why this place" reworded by Bedrock (with number check) | **Built in the backend (`/api/explain`), not used by the web app yet** |
| Login / roles for caterers, volunteers, NGOs | **Not built**: anyone with the link can post and mark pickups. Fine for a demo, not for real use |
| Safety triage with per-dish countdown, hard block | **Built** |
| Matching with split across recipients, capacity, veg rules, opening hours | **Built** |
| Volunteer dispatch, urgent drop first | **Built** |
| Cold-night priority (live Open-Meteo minimum temperature) | **Built** |
| Pickup safety check, "not safe" path, delivery with photo | **Built** |
| FSSAI Schedule 2 record + PDF | **Built** |
| Muhurtham surge calendar (real dates) | **Built**; no "Nx pickups" multiplier yet, because we have no history to base it on |
| Impact counter (meals, kg) | **Built**; counts delivered drops only, kg at 0.25 kg per serving (an assumption, labelled) |
| CO2e avoided | **Not built on purpose**: no verified factor yet |
| Step Functions, DynamoDB, S3, SNS, Scheduler, Location, Budgets | **Deployed to ap-south-1 and checked with one live rescue** (Step Functions run, DynamoDB records, two Scheduler timers, Amazon Location routes). Not yet seen live: a timer firing, S3 photo upload, SNS email delivery |
| WhatsApp intake (AWS End User Messaging Social) | Planned |
| Pre-event surplus predictor, cook-less advisor, wedding-card QR, volunteer streaks | Planned |
| Real NGO data, real vessel photos | Not available yet; all recipients and volunteers are mock |

---

## Data sources and freshness

| Data | Source | Freshness |
| --- | --- | --- |
| Tonight's minimum temperature | [Open-Meteo](https://open-meteo.com/) forecast API, Vijayawada coordinates | Fetched live on each rescue; the app shows the value and source |
| Muhurtham dates Dec 2026 – Jan 2027 | [VedicFeed](https://www.vedicfeed.com/) marriage muhurat list (New Delhi panchang) | Retrieved 19 Dec 2026, in `data/muhurtham.json` |
| Recipients and volunteers | **Mock**, real Vijayawada localities | `data/seed_vijayawada.json` |
| Road travel time | Amazon Location Service when deployed; labelled estimate otherwise | Per request |
| FSSAI record fields | Food Safety and Standards (Recovery and Distribution of Surplus Food) Regulations, 2019, Schedule 2 ([Ecolex/FAOLEX](https://www.ecolex.org/details/legislation/food-safety-and-standards-recovery-and-distribution-of-surplus-food-regulations-2019-lex-faoc194992/), [Packaging South Asia](https://packagingsouthasia.com/type-of-article/industry-news/fssai-notifies-food-recovery-and-distribution-of-surplus-food-regulations-2019/), [Food Safety Helpline](https://foodsafetyhelpline.com/fssai-drafts-the-recovery-and-distribution-of-surplus-food-regulations-2019/)) | Regulation text, 2019 |
| Wedding food waste (10–20%, up to 40%) | [Food Tank](https://foodtank.com/?p=27150), [Robin Hood Army #ExtendedGuestList](https://robinhoodarmy.com/extended-guest-list) | Cited in the pitch only |

Typefaces: [Marcellus](https://fonts.google.com/specimen/Marcellus) and [Hind](https://fonts.google.com/specimen/Hind), SIL Open Font License 1.1, served from `web/fonts/`. All patterns, snow and ice are drawn in code.

## AI tools used

- Claude (Anthropic) helped write the code and docs.
- Amazon Bedrock (optional at runtime) for photo suggestions and rewording, behind a Guardrail.

## Team

WeMakeDevs x AWS Winter Hacks 2026 entry. Idea and design doc by Amaresh.
