# Shaadi Surplus: team handover

Written about 1 AM IST, **Sunday 20 Dec 2026**. Submission closes **midnight IST tonight (Sun 20 Dec)**.

Vishnu is handing this over to the rest of the team. This file is everything you need to finish: what is built, what the AWS account can and cannot do, exact commands, a timed to-do list, the video script and the submission checklist. Read the [README](README.md) first for the pitch and architecture.

---

## 1. Thirty-second context

- **Hackathon:** WeMakeDevs x AWS Winter Hacks 2026 (event 03 of the Bharat Builds Tour). Theme: winter and the festive season. Submission = public repo + write-up + **demo video under 3 minutes**. No live demo: the video is all judges see.
- **Judging:** idea and impact · **built on AWS (mandatory to win)** · design and usability · execution ("one working feature beats five unfinished ones") · demo video.
- **Our idea:** Shaadi Surplus, from Amaresh's handover doc (18 Dec). Wedding caterer at 12:40 AM has leftover food → app says per dish how long it stays safe, splits it across night shelters, dispatches a volunteer, files the FSSAI donation record.
- **Team playbook rules:** one named person, one painful moment, one decision. Show data sources and freshness. AWS visibly used **and shown in the video**. Code decides, AI only words. Honest built-vs-planned table (it is in the README).
- **GRID DNA** (the earlier smart-meter app in this repo) was for a different hackathon. It is removed from `main` and kept on the [`grid-dna`](https://github.com/ZeonEndOnly/winterhack/tree/grid-dna) branch. Ignore it for Winter Hacks.

---

## 2. What is built and working

All of this runs locally today, with **32 passing tests** and a full browser run (post → pickup → deliver → Tonight, desktop and mobile, no JS errors).

| Area | Status | File |
| --- | --- | --- |
| Safety rule (countdown per dish, hard block) | Done | `backend/surplus/rules.py` |
| Matching + split across up to 4 recipients | Done | `backend/surplus/match.py` |
| Volunteer dispatch (most urgent first, vehicle capacity) | Done | `backend/surplus/match.py` |
| Cold-night priority (live Open-Meteo min temp ≤ 10 °C) | Done | `backend/surplus/weather.py` |
| Travel time (Amazon Location, labelled estimate fallback) | Done | `backend/surplus/geo.py` |
| Photo estimate via Bedrock (optional) | Done, but Bedrock is blocked on our account | `backend/surplus/estimate.py` |
| "Why this place" reword with number check (optional) | Backend only; the web app doesn't call it yet | `backend/surplus/explain.py` |
| Veg fail-safe, pickup/delivery time checks | Done | `rules.py`, `api.py` |
| FSSAI Schedule 2 record + PDF | Done | `backend/surplus/fssai.py` |
| Muhurtham calendar (real VedicFeed dates) | Done | `backend/surplus/forecast.py`, `data/muhurtham.json` |
| Impact (delivered drops only) | Done | `backend/surplus/impact.py` |
| Pickup check / not-safe / deliver with photo | Done | `api.py`, `web/app.js` |
| Recheck that expires unpicked drops | Done | `backend/surplus/workflow.py` |
| Local JSON store and DynamoDB store | Done (DynamoDB tested with moto) | `backend/surplus/store.py` |
| Web app (accessible, mobile, dark mode) | Done | `web/` |
| AWS template (SAM, cfn-lint clean) | Done, **not deployed yet** | `infra/template.yaml` |
| Deploy script (build, package, deploy, seed) | Done, bundle tested locally | `scripts/deploy.py` |

### Run it now

```bash
git clone https://github.com/ZeonEndOnly/winterhack.git
cd winterhack/backend
python -m surplus.local_server          # open http://localhost:8000
```

To record the night scene in daytime:

```bash
SURPLUS_FAKE_NOW=2026-12-20T00:40:00+05:30 SURPLUS_FAKE_MIN_C=9 python -m surplus.local_server
```

(Windows PowerShell: `$env:SURPLUS_FAKE_NOW="2026-12-20T00:40:00+05:30"; $env:SURPLUS_FAKE_MIN_C="9"; python -m surplus.local_server`)

Tests: `cd backend && pip install -r requirements-dev.txt && pytest -q`

---

## 3. AWS account status (read before you touch AWS)

| Item | Status | What to do |
| --- | --- | --- |
| Plan | AWS **Free plan with credits** (about $180 credit left at last check). Region **ap-south-1 (Mumbai)** only | **Never upgrade the plan.** Never join AWS Organizations. Never enter a card for anything |
| Sign-in | The account is used as **root** | Fine for tonight. After the hackathon, create an IAM user and stop using root |
| CLI login on Vishnu's PC | Profile `jetstreamhacker`, **expired** | `aws login --profile jetstreamhacker` (opens a browser), then `aws sts get-caller-identity --profile jetstreamhacker` to check |
| Bedrock (Claude and Nova) | **Blocked**: "Operation not allowed" | Deploy without `--vision-model`. The app works with manual dish entry. If it gets unblocked, redeploy with `--vision-model apac.amazon.nova-lite-v1:0` |
| CloudFront | **Blocked** until the account is verified | Not needed: the API Lambda serves the web app |
| Lambda concurrency | Account limit is **10** | Fine for a demo; the template does not reserve concurrency |
| Amazon Location | Expected to work; if it errors the app falls back to a labelled estimate | Deploy with `--no-location` if it causes trouble |
| **Old GRID DNA stack** | **Still running** in ap-south-1 (EC2 host + API). It is spending credits and is not part of this submission | Delete it from the CloudFormation console (stack named grid-dna) **only after the account owner says yes**. Deleting is permanent |
| Budget email | Set with `--alert-email` at deploy | Use the team email the account owner gave. **Do not commit personal emails to this public repo** |

### Cost guard built into the template

- `UsageBudget` ($10 by default, credits not counted): emails at 50% and 100%. At 100%, a **Budget Action attaches a deny policy** that cuts Bedrock and Location from both functions.
- `RealMoneyBudget` ($1, real money only): alert at 1%, same deny action. If anything ever tries to bill a card, you hear about it right away.
- Everything else (Lambda, API Gateway, DynamoDB on-demand, Step Functions Express, S3, SNS email, Scheduler) costs cents at demo volume.
- API Gateway is throttled to 10 requests a second (bursts of 20). Photos are deleted after 30 days.

---

## 4. Deploy: exact steps

Needs Python 3.10+, AWS CLI v2. Takes about 5 minutes.

```bash
# 1. Sign in
aws login --profile jetstreamhacker
aws sts get-caller-identity --profile jetstreamhacker     # must print the account, region ap-south-1

# 2. Deploy (from the repo root)
python scripts/deploy.py --profile jetstreamhacker --alert-email <team email>
#   options: --no-location   --usage-budget 10   --stack shaadi-surplus
#   only if Bedrock works:  --vision-model apac.amazon.nova-lite-v1:0

# 3. Confirm the SNS subscription email ("AWS Notification - Subscription Confirmation") in that inbox
# 4. Open the AppUrl the script prints. Post one rescue, check the result card.
```

What the script does: builds `build/lambda` (backend + web + data), creates a private deploy bucket, runs `aws cloudformation package` and `deploy` for `infra/template.yaml`, seeds DynamoDB by invoking the workflow Lambda with `{"seed": true}`, and prints the URL.

**Remove everything:** `python scripts/deploy.py --profile jetstreamhacker --destroy`

### If deploy fails

| Error | Fix |
| --- | --- |
| `Token has expired` / `ExpiredToken` | Step 1 again |
| Guardrail or Bedrock `AccessDenied` | The guardrail is only created when a model ID is given. Deploy without `--vision-model` |
| `geo-routes` / Location error | Redeploy with `--no-location` |
| `ROLLBACK_COMPLETE` | Delete the failed stack (`--destroy`) and run again |
| Budgets action error | Budgets need the account's billing access; if it blocks the deploy, comment out `CutPaidOnUsage` and `CutPaidOnRealMoney` in the template, deploy, and set a budget by hand in the Billing console |
| Concurrency error | Another stack is using the 10 slots; check Lambda console |
| Location suddenly shows "estimate" right after deploy | The usage budget counts the whole account this month, including the old GRID DNA server. If that's already over $10, the budget action cuts Location at once. Redeploy with `--usage-budget 30` (credits still cover it; the $1 real-money budget still guards cash) |

### What to show in the video from AWS

1. **Step Functions console** → `RescueWorkflow` → latest execution → graph view (Triage → Match → Dispatch → Notify green).
2. **DynamoDB** → table → Explore items → the rescue item.
3. **SNS email** arriving on a phone.
4. **EventBridge Scheduler** → the one-time recheck schedule.
5. **CloudFormation** stack resources list (one shot shows all services).

---

## 5. To-do list for Sunday 20 Dec (times IST)

Priority order. Stop adding features at 6 PM, whatever happens.

### Must do

- [ ] **(Morning)** Decide owners: deploy, video, write-up, submission form. Put names here.
- [ ] **(By 11 AM)** Run locally, click through once, read the README so everyone tells the same story.
- [ ] **(By 1 PM)** Account owner: `aws login`, then deploy (section 4). Confirm SNS email. Post one rescue on the live URL.
- [ ] **(By 1 PM)** Account owner decides: delete the old GRID DNA stack (saves credits) — yes or no.
- [ ] **(By 2 PM)** Put the live AppUrl at the top of the README.
- [ ] **(By 3 PM)** Take 2–3 real photos of vessels / leftovers (any kitchen) for the video. If Bedrock is still blocked, the photo is stored and dishes are typed; say so honestly.
- [ ] **(By 6 PM) Feature freeze.**
- [ ] **(6–8 PM)** Record the video (script in section 6). Under 3 minutes. Upload to YouTube (public or unlisted).
- [ ] **(By 9 PM)** Write-up (draft in section 7), README check, submit on the WeMakeDevs form. **Do not wait until 11:59 PM.**

### Should do (only if must-do is done before 4 PM)

- [ ] Ask No Food Waste (operates in Tadepalligudem, AP) or a local Robin Hood Army chapter for a one-line quote or a "we'd pilot this" message. Quote it in the write-up only if it is real.
- [ ] Ask the same NGO whether they accept the **2-hour** window. Until then, the README says it is the common guideline, not their rule.
- [ ] Architecture slide (one image) for the video: reuse the mermaid diagram from the README (render at mermaid.live).
- [ ] Short GIF of the flow at the top of the README.

### Known gaps (say them honestly if asked)

- No login: anyone with the link can post or mark pickups. Throttling and the budgets limit the damage.
- The vessel photo is saved only when "Estimate from photo" is pressed, and photos aren't shown in the app.
- Not checked against sources yet: the muhurtham dates (VedicFeed) and the food-waste percentages. Open the links in the README once before quoting them.

### Don't do tonight

- WhatsApp intake, pre-event predictor, cook-less advisor, QR certificates, leaderboards. They are in the "planned" column. Adding them half-built hurts the execution score.
- CO2e numbers. We have no verified factor; leaving it out is a deliberate, honest choice.
- Upgrading the AWS plan, adding a card, or turning on anything not in the template.

### After the hackathon

- [ ] Delete the stack (`--destroy`) or keep it up for judging; a reminder is set for Tue 22 Dec.
- [ ] Stop using root: create an IAM user / Identity Center user.
- [ ] Real NGO and shelter data, real vessel photos to test the vision model.

---

## 6. Video script (under 3 minutes)

Record the app with `SURPLUS_FAKE_NOW` set to 00:40 so the clock matches the story (the page follows the server's clock). Every number on screen comes from the app; do not edit numbers in post.

Before recording, start with fresh data so every volunteer is free: locally delete `backend/local_db.json`; on AWS run `python scripts/deploy.py --profile jetstreamhacker --reset-demo`. Don't name a calendar date in the voice-over: the app correctly says there are no muhurtham dates until 15 Jan (kharmas).

A tip for a clean result card: with the mock volunteers, one drop over 30 servings may show "still needs a volunteer" (only the car and the auto carry more than 30). That is honest; either show it ("the shelter can collect it") or keep each dish under about 120 servings.

| Time | Shot | Voice-over |
| --- | --- | --- |
| 0:00–0:15 | Dark wedding hall / vessels (stock or own footage), clock 12:40 AM | "12:40 AM, a wedding night in Vijayawada. Ramesh the caterer has 40 kilos of biryani, dal and paneer. The hall wants the vessels back. Two kilometres away, a night shelter has no dinner." |
| 0:15–0:45 | Phone: Post surplus, photo, dishes, cooking times, kept hot | "Ramesh takes a photo and confirms the dishes. That's all he types." |
| 0:45–1:15 | Result card: countdown per dish, one dish blocked, drops to 3–4 places, the Tonight weather card | "The safety rule — not the AI — gives each dish a countdown. [Read the real minutes off the screen.] Anything too close to closing is blocked. On a cold night — under 10 degrees on the live Open-Meteo forecast — shelters and street clusters go first." If you record with `SURPLUS_FAKE_MIN_C=9`, the card says "demo override": say "here we've set a cold night for the demo". Vijayawada's real forecast low is around 21 °C, so never say "tonight is 9 degrees". |
| 1:15–1:45 | Step Functions graph in the console, then SNS email on a phone | "Every rescue runs as one AWS Step Functions workflow: triage, match, dispatch, notify. The volunteer gets the alert, and EventBridge sets a timer to expire anything not picked up." |
| 1:45–2:10 | Volunteer: pickup checks, deliver, FSSAI PDF | "At pickup the volunteer checks the food. On delivery, the FSSAI donation record the 2019 surplus-food regulations require is filed automatically." |
| 2:10–2:35 | Tonight tab: meals delivered, muhurtham calendar | "Meals delivered tonight. And the next auspicious wedding dates, so NGOs know which nights will be busy." |
| 2:35–2:55 | Architecture slide + "built vs planned" | "API Gateway, Lambda, Step Functions, DynamoDB, S3, SNS, EventBridge, Amazon Location, with a budget kill-switch. Recipients are mock data today. Robin Hood Army and No Food Waste supply the people — we're the layer they plug into." |

Say "Ramesh is a persona" or show "(mock)" labels on screen once. Show the data source labels (Open-Meteo, VedicFeed) on screen.

---

## 7. Write-up draft (paste into the submission form, then edit)

> **Shaadi Surplus** helps a wedding caterer at 12:40 AM decide, in two minutes, whether leftover food is still safe and where it should go. India's winter is peak wedding season; 10–20% of wedding food is wasted (Food Tank, citing Feeding India), and weddings end exactly when night shelters need hot food.
>
> The caterer posts a photo and confirms the dishes. A deterministic rule gives each dish a safety countdown (2 h for high-risk food such as rice, dairy and meat; 4 h for low-risk; clock from off-heat time if kept hot) and blocks anything too close to closing. The app splits food across up to four shelters, orphanages, old-age homes and street clusters by veg rules, opening hours, capacity and travel time; on cold nights (live Open-Meteo minimum temperature ≤ 10 °C) shelters move up. The nearest free volunteer gets the most urgent drop. Pickup and delivery are checked by people, and every rescue files the FSSAI Schedule 2 donation record as a PDF. A muhurtham calendar (VedicFeed dates) warns NGOs of busy nights.
>
> **AWS:** API Gateway + Lambda, Step Functions (Express) running triage → match → dispatch → notify, DynamoDB, S3, SNS, EventBridge Scheduler, Amazon Location Service, AWS Budgets with a Budget Action kill-switch; Bedrock vision and Guardrails are wired in but optional (blocked on our account during the event).
>
> **Honest limits:** recipients and volunteers are mock data in real Vijayawada localities; the 2-hour window is the common food-safety guideline and still needs NGO sign-off; no CO2e figure because we have no verified factor. AI tools used: Claude for coding help; Amazon Bedrock at runtime (optional).

---

## 8. Submission checklist

- [ ] Everyone checked in on the [Winter Hacks page](https://www.wemakedevs.org/aws/winter) and verified with an **AWS Builder Center** profile.
- [ ] Repo public: https://github.com/ZeonEndOnly/winterhack (it is).
- [ ] README has the live URL, built-vs-planned table, data sources, AI tools used (all but the URL are there).
- [ ] YouTube video **under 3:00**, shows AWS consoles, link in README and form.
- [ ] Write-up submitted.
- [ ] Submitted before midnight IST Sun 20 Dec. Rules: https://www.wemakedevs.org/aws/rules

---

## 9. Open questions

1. Who owns deploy, video, write-up, submission? (Fill in section 5.)
2. What rescue-window cutoff will an NGO partner sign off on? (2 h is in the code: `WINDOW_HOURS` in `rules.py`.)
3. Can a real NGO give a quote or pilot message?
4. Verified kg-to-CO2e factor for cooked food, if we want that number later.
5. WhatsApp intake via AWS End User Messaging Social: check availability in ap-south-1 before promising it.

## 10. How the code fits together (for whoever edits it)

- `api.py` `handler()` takes API Gateway HTTP API v2 events and also direct invokes: `{"step": ..., "rescue_id": ...}` from Step Functions, `{"seed": true}` and `{"reset_demo": true}` from the deploy script, `{"recheck": id}` from the Scheduler.
- If Step Functions is throttled or fails, `create_rescue` runs the same steps inside the API Lambda and writes `workflow_fallback` in the rescue's timeline, so the caterer still gets an answer.
- `create_rescue` runs the Step Functions state machine synchronously when `STATE_MACHINE_ARN` is set, otherwise the same steps in-process (`workflow.run_all`). Same code path, so local behaviour equals AWS behaviour.
- `store.get_store()` picks DynamoDB when `TABLE_NAME` is set, else the local JSON file.
- To change the safety window: `rules.py` (`WINDOW_HOURS`, `SAFETY_MARGIN_MIN`). To change ranking: `match.py`. Add a test in `backend/tests/` for any rule change.
- The web app is plain HTML/CSS/JS, no build step. It calls `/api/...` on the same origin.
