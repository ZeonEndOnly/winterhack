# Handover: where Shaadi Surplus stands

Read [README.md](README.md) first for what the app does and how to run and deploy it.
This file is the short list of what is done and what is left. **Submission closes at midnight IST, 20 Dec 2026.**

## Done

- **App, end to end:** post surplus, safety windows per dish, matching to shelters, volunteer dispatch,
  pickup check (3 checks or "not safe"), delivery, FSSAI Schedule 2 PDF, and the Tonight view.
- **Frontend:** wedding-night winter design (muggu backdrop, toranam, settling snow, ice buttons).
  It picks a quality level for each device. Add `?quality=high` to the URL to keep full effects for the video.
  Light and dark themes: follows the device until someone presses the sun/moon button in the header. Pick one before recording.
- **Late food:** once a drop is past its safety window, the page says "Too late to collect" and shows no pickup button. The server refuses it too.
- **AWS (ap-south-1):** an earlier version is deployed and was checked with one live rescue.
  Step Functions, DynamoDB, Amazon Location, EventBridge Scheduler and SNS all ran.
  The live URL isn't public because the app has no login. Ask the team for it.
- **Repo is clean:** no keys, emails or account IDs in the code or the history. Settings go in `.env` (git-ignored), copied from `.env.example`.

## Checked locally on the current main

- The full journey works at desktop and phone size (post → pickup → deliver → PDF → Tonight), in light and dark, with no browser errors.
- Fonts and the web app are served by the API Lambda. Binary fonts are sent base64-encoded.

## Left to do, in order

1. **Deploy the current main.** The live stack still runs an older version.
   Run `aws login --profile <profile>`, then `python scripts/deploy.py`.
   Then post one test rescue on the live URL.
2. **Put the automated tests back in the repo.** The team chose to keep tests public, but `backend/tests/` didn't come across in the restructure.
   52 tests pass in the private copy on the team PC. Copy them in, along with `requirements-dev.txt`.
3. **Confirm the parts never seen live:** a recheck timer firing (EventBridge Scheduler), the SNS email arriving, and an S3 photo upload.
4. **Try real phones:** one cheap Android and one iPhone. So far only simulated slow devices have been tested.
5. **Record the 3-minute video:**
   - Reset demo data first: `python scripts/deploy.py --reset-demo`.
   - Show the Step Functions graph: Console → Mumbai → Step Functions → `shaadi-surplus-rescue` → Executions.
   - Don't claim a cold night. The real forecast low was about 21 °C, and the app says so.
6. **Fill in the built-vs-planned table** in the submission. AI photo estimates are off because Bedrock is blocked on the account.

## Cost guard rails

- The account runs on credits.
- AWS Budgets sends email alerts only: usage over $10 a month, or any real charge over $0.01.
- Don't upgrade the account plan or join AWS Organizations.
- To delete everything: `python scripts/deploy.py --destroy`.
