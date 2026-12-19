# 3-minute video script (target 2:50)

Record screen + voice at 1080p. Use the deployed URL so the `ap-south-1.compute.amazonaws.com` address is visible in the address bar.

> If AWS has not yet enabled Bedrock on the account when you record, the brief shows "Fixed template". Then say "code writes the brief from a fixed template; Bedrock words it once enabled" at 0:35, and skip the caught-number example at 0:50 (show the number checker in the README instead). Don't claim Bedrock ran.

| Time | Screen | Voice-over |
|---|---|---|
| 0:00-0:15 | Title card over a city at dusk: "5:30 PM, December" | "It's 5:30 on a December evening. In thirty minutes, lights, geysers and heaters come on across the city, and the grid hits its peak. Priya plans demand for the discom. She has smart-meter data for every home, and one question." |
| 0:15-0:35 | Home page: Tonight's brief card | "Who do I ask to shift load tonight, and would it help? GRID DNA answers on one card: approach the evening peakers first; they use most of the peak's energy; a 10% shift cuts the system peak by about this much." |
| 0:35-0:50 | Click 🔊 Listen, switch to हिंदी | "Bedrock writes it, in English or Hindi, and Polly reads it out. EventBridge already wrote it at 5:30, before anyone asked." |
| 0:50-1:15 | Expand the source caption; show "Why the AI draft was not used" example | "But the AI never decides. Code computes every number. A Bedrock Guardrail blocks accusations and personal data, and a checker rejects any number the facts don't contain. Here it caught one, and showed the safe template instead." **(signature moment)** |
| 1:15-1:45 | Simulator: drag shift 10→20%, participation 100→50% | "Priya can test it. Move 20% of peak use to midday with half the homes taking part. The peak drops, the energy is only moved, never 'saved', and the same scenario runs on AWS Lambda to prove the numbers match." |
| 1:45-2:05 | Action centre | "Each action has its evidence, assumptions and confidence. Meters that look odd are flagged for review. Never theft, never a fault, until a person checks." |
| 2:05-2:20 | Fingerprints page, then data quality expander | "Behind it: every 15-minute reading cleaned with explicit flags, nothing deleted or zero-filled, homes grouped into fingerprints by K-Means." |
| 2:20-2:45 | "How it runs on AWS" page: table + diagram + live health; quick cut to CloudFormation stack in the console | "All of it runs in Mumbai, from one SAM template: S3, Lambda, API Gateway, Bedrock with Guardrails, Polly, DynamoDB, EventBridge, EC2 and AWS Budgets. Each has one job." |
| 2:45-2:55 | Home page with stale-data refusal (set MAX_DATA_AGE_DAYS low, or show test) | "And if the data is a week old, it says so and refuses to advise. GRID DNA: the evening peak, decided before it starts." |

Checklist before upload: under 3:00 · AWS visible on screen · opens while signed out · link in README.
