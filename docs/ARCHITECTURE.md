# Shaadi Surplus: architecture

How one rescue moves through AWS, and how the data is stored. Implemented in `infra/template.yaml`, `backend/surplus/workflow.py`, `backend/surplus/rescues.py` and `backend/surplus/store.py`.

## 1. The rescue lifecycle

The stages are **post/estimate → triage → match → dispatch → confirm**. They are split across two places, because they happen on two time scales:

| Stage | When it happens | Where it runs | Why there |
| --- | --- | --- | --- |
| Estimate | Before posting, while the caterer is still on the form | `POST /api/estimate` (API Lambda, Bedrock optional) | The caterer must confirm the AI's guess **before** anything is decided, so it cannot be inside the workflow |
| Triage → Match → Dispatch → Notify → ScheduleRecheck | Seconds after the caterer taps Post | **Step Functions EXPRESS workflow `RescueWorkflow`**, started with `StartSyncExecution` | The caterer needs the answer on screen right away. Express sync returns the result in a few seconds |
| Confirm (pickup, delivery) | 10 minutes to 2 hours later, by a person | `POST /api/rescues/{id}/drops/{Dn}/pickup` and `/deliver` | Humans confirm at their own pace. An Express workflow can't wait longer than 5 minutes |
| Expire what nobody picked up | 5 min before each drop's earliest window closes | **EventBridge Scheduler**, one one-time schedule per drop → workflow Lambda `{"recheck": id}` | A timer, not a poll; each deletes itself after running |

```mermaid
stateDiagram-v2
  [*] --> posted: caterer confirms dishes
  posted --> blocked: Triage finds no dish routable
  posted --> matched: Match
  matched --> dispatched: Dispatch (volunteer found)
  matched --> needs_volunteer: Dispatch (nobody free)
  dispatched --> picked_up: 3 safety checks, and food can still arrive 15 min before closing
  dispatched --> rejected_at_pickup: volunteer marks "not safe"
  dispatched --> expired: Scheduler recheck, window closing
  picked_up --> delivered: servings + optional photo, before the window closes
  picked_up --> expired: delivery attempted after the window closed
  delivered --> [*]: FSSAI DONATION item written
```

(States above are per drop, except `posted`/`blocked`, which are for the whole rescue. A rescue is `closed` once every drop is delivered, expired or rejected.)

## 2. Step Functions: `RescueWorkflow` (EXPRESS)

```mermaid
flowchart TD
  S([StartSyncExecution<br/>input: rescue_id]) --> T[Triage<br/>rule: countdown per dish]
  T --> C{Routable?}
  C -- "status = blocked" --> N
  C -- otherwise --> M[Match<br/>rank + split across ≤4 places<br/>cold-night bonus]
  M --> D[Dispatch<br/>most urgent drop first,<br/>nearest free volunteer]
  D --> N[Notify<br/>SNS email]
  N --> R[ScheduleRecheck<br/>EventBridge Scheduler at&#40;&#41;]
  R --> E([End: rescue summary])
```

| State | Lambda payload | Reads | Writes | Output |
| --- | --- | --- | --- | --- |
| Triage | `{"step":"triage","rescue_id"}` | RESCUE item | each dish's `risk`, `window`, `routable`; rescue `status` = `blocked` if none routable | `{rescue_id, status}` |
| Routable? (Choice) | | `$.status` | | goes to Notify if `blocked`, else Match |
| Match | `{"step":"match",...}` | RESCUE, all RECIPIENT, tonight's load (RESCUEs from the last 12 h), Open-Meteo min temp, Amazon Location routes | `drops[]`, `unplaced[]`, `cold_night` | `{rescue_id, status}` |
| Dispatch | `{"step":"dispatch",...}` | RESCUE, all VOLUNTEER, busy volunteers tonight | each drop's `volunteer`, `status`, `why`; rescue `summary` | `{rescue_id, status}` |
| Notify | `{"step":"notify",...}` | RESCUE | SNS publish (email to volunteers), only if there is food to pick up | `{rescue_id, status}` |
| ScheduleRecheck | `{"step":"schedule_recheck",...}` | RESCUE | One Scheduler schedule per drop, `recheck-<id>-<Dn>` (Asia/Kolkata, deletes itself after running); rescue `recheck_at` = the first one | `{rescue_id, status}` |

Design choices:

- **Every step loads and saves the rescue by id.** State passed between steps stays tiny (`rescue_id`, `status`), well under the 256 KB limit, and any step can be re-run alone.
- **Each step retries** Lambda service errors and throttling twice (1 s, then 2 s). New AWS accounts have a low Lambda concurrency limit, so throttling is the most likely failure.
- **Same code locally.** Without `STATE_MACHINE_ARN`, the API runs the same five step functions in order (`workflow.run_all`). Calling the steps one by one gives the same result as the local run.
- **Fallback:** if `StartSyncExecution` is throttled or fails, the API Lambda runs the same five steps itself and records `workflow_fallback` in the timeline. The pickup email is sent once, even if the steps run again.
- **Logging is ALL with execution data**, because Express runs only appear in the console's execution list when logged. The data logged is just the rescue id and status.
- **Express, not Standard:** about $1 per million requests vs $25 per million state transitions, synchronous result, and logs go to CloudWatch Logs.
- **No lost updates:** every RESCUE item has a revision number `rev`. A save is a conditional write on that number, so two people acting at once can't overwrite each other; the second one is replayed on the newer version.
- **No double posts:** the browser sends a `request_id` with each post, and the rescue id is derived from it. Sending the same post again returns the first rescue.

## 3. DynamoDB: one table, on-demand

Table `<stack>-table`, keys `pk` (string, partition) and `sk` (string, sort), `PAY_PER_REQUEST`. Each item stores its body as a JSON string in `doc`, so floats and nested lists need no conversion.

| Entity | `pk` | `sk` | Holds | Written by |
| --- | --- | --- | --- | --- |
| Rescue (**events**) | `RESCUE` | `SS-XXXXXX` | Venue, donor, **dishes[]** (with risk and window), drops[], unplaced[], pickups[], timeline[], cold_night, summary, status | API (post), every workflow step, pickup/deliver, recheck |
| Dish (**dishes**) | embedded in the rescue | | name, veg, servings, cooked_at, kept_hot, off_heat_at, estimated_by, risk, window, routable | Triage |
| Recipient (**recipients**) | `RECIPIENT` | `R01`…`R10` | name, type (shelter, orphanage, old-age home, street cluster), lat/lon, capacity, accepts_nonveg, opening hours (`open`), area | Seed (deploy script) |
| Volunteer (**volunteers**) | `VOLUNTEER` | `V01`…`V05` | name, vehicle, lat/lon, available | Seed |
| Donation log (**donations log**) | `DONATION` | `<rescue id>#<drop id>` | rescue_id, drop_id, recipient_id, served, delivered_at, rows[] = FSSAI Schedule 2 fields per dish | Deliver |

### Access patterns

| Need | Query |
| --- | --- |
| Open one rescue | `GetItem(pk=RESCUE, sk=id)` |
| List rescues / tonight's load | `Query(pk=RESCUE)`, filtered by `created_at` in code |
| All recipients, all volunteers | `Query(pk=RECIPIENT)`, `Query(pk=VOLUNTEER)` |
| FSSAI log for audits | `Query(pk=DONATION)`; one rescue's entries: `begins_with(sk, "<rescue id>#")` |

Why dishes are embedded and not separate items: a rescue has at most 12 dishes, they are always read with the rescue, and triage updates all of them at once. One item means one read and one write per step.

Why everything sits under a few partition keys: at one city's volume (tens of rescues a night), one query per type is simpler than indexes. **If this grows past a few thousand rescues a night**, change `pk` to `RESCUE#<yyyy-mm-dd>` so each night is its own partition, and add a GSI on `volunteer_id` for "my pickups". Neither is needed yet.

### Example RESCUE item (`doc`, trimmed)

```json
{
  "id": "SS-31DB43", "created_at": "2026-12-20T00:40:00+05:30", "status": "dispatched",
  "donor": {"name": "Ramesh Caterers (persona)"},
  "venue": {"name": "Sri Lakshmi Function Hall (mock)", "address": "Benz Circle, Vijayawada", "lat": 16.497, "lon": 80.656},
  "dishes": [{
    "name": "Paneer butter masala", "veg": true, "servings": 60,
    "cooked_at": "2026-12-19T23:45:00+05:30", "kept_hot": false, "estimated_by": "caterer",
    "risk": "high", "routable": true,
    "window": {"clock_start": "2026-12-19T23:45:00+05:30", "closes_at": "2026-12-20T01:45:00+05:30",
               "minutes_left": 65, "status": "open", "reason": "65 min left (high risk, 2 h from cooking)."}
  }],
  "cold_night": {"min_c": 9, "cold": true, "source": "..."},
  "drops": [{"drop_id": "D1", "recipient_id": "R03", "items": ["..."], "status": "dispatched", "volunteer": {"...": "..."}}],
  "timeline": [{"at": "2026-12-20T00:40:00+05:30", "event": "posted"}, {"event": "triage"}, {"event": "match", "cold_night": true}]
}
```

### Example DONATION item

```json
{"pk": "DONATION", "sk": "SS-31DB43#D1",
 "doc": "{\"rescue_id\": \"SS-31DB43\", \"drop_id\": \"D1\", \"recipient_id\": \"R03\", \"served\": 60, \"delivered_at\": \"2026-12-20T01:10:00+05:30\", \"rows\": [{\"Donor name\": \"Ramesh Caterers (persona)\", \"Food distribution organisation\": \"...\", \"Product name\": \"Paneer butter masala\", \"Quantity donated\": \"...\", \"Food temperature\": \"...\"}]}"}
```

## 4. Other stores

| Data | Where | Lifetime |
| --- | --- | --- |
| Vessel and delivery photos | S3 `<stack>-photos-…`, private, keys `photos/<date>/surplus-…` and `photos/<date>/delivery-…` | Deleted after 30 days |
| FSSAI PDF | Generated on request from the RESCUE item (`/fssai.pdf`) | Not stored; always matches the data |
| Workflow logs | CloudWatch Logs | 7 days |
