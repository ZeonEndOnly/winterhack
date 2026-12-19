# GRID DNA: write-up (draft for the submission form)

**Problem.** Every winter evening in Indian cities, lights, geysers and room heaters come on together between 18:00 and
22:00. Distribution companies now have smart-meter data for every home, but a demand planner still has no quick answer
to the one question that matters at 17:30: *which consumers should we ask to shift load tonight, and would it help?*
Dashboards show everything and decide nothing.

**Who it's for.** A demand-side planner at a city discom (persona: Priya). One decision, every evening.

**What we built.** GRID DNA turns raw 15-minute meter readings into one card: the consumer segment to approach first,
its share of peak energy, and the expected cut to the system peak from a 10% shift, with confidence and data age.
A simulator lets the planner test shift size and participation. An action centre lists recommendations with their
evidence and assumptions, plus meters that need a review (never "theft").

* Module A cleans the data with explicit quality flags (missing, negative, spike, duplicate, register mismatch), never
  deleting or zero-filling, detects cumulative registers and resets, builds load "fingerprints" and finds segments with
  K-Means, named in plain language from their evidence.
* Module B finds the recurring peak window, each segment's Peak Contribution Share, a Peak Relief Potential Score with
  documented weights, an energy-conserving simulator, statistical anomaly screens joined to meter events, and
  rule-based recommendations.
* The brief: code computes every number; Amazon Bedrock only words it (English or Hindi) under a Bedrock Guardrail;
  a checker rejects any number, time or accusatory word that is not in the facts and falls back to a fixed template;
  if the data is over 7 days old, it refuses to advise.

**Where AWS fits.** One SAM template in ap-south-1: S3 (artifacts), Lambda + API Gateway (decision, simulator, brief,
speech), Bedrock + Guardrails (wording, safety), Polly (brief read aloud), DynamoDB (log of every brief and how it was
produced), EventBridge (writes the brief at 17:30 IST, before the peak), EC2 (dashboard, no login; CloudFront HTTPS ready in the template once the account is verified).

**Hard part.** Trust. Meter data is messy and partial, and an AI that invents a number or hints at theft is worse than
no AI. So quality flags are carried end to end, every page shows its source and age, the simulator conserves energy
exactly (tested), and the AI's output is verified against the facts before anyone sees it.

**AI tools used.** Claude (via Claude Code) for coding assistance; Amazon Bedrock and Amazon Polly inside the product.

**Status.** See the built-vs-planned table in the README. Real hackathon meter data was not available during the build;
the pipeline was tested on synthetic data with planted problems, all of which it caught.
