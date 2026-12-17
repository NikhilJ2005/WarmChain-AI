# WarmChain AI — Build Plan (Winter Hacks, 17–20 Dec 2026)

> Brief: **Blanket Run** — turn donated blankets/jackets into delivered help.
> *The hard part:* keep stock accurate when two volunteers claim the same bundle,
> or a shelter's needs change mid-route.

Source of truth for scope: `WarmChain_AI_Detailed_Execution_Plan.pdf` (v2.0).
This file holds the **decisions that refine it** and the build order we follow.

**Confirmed (17 Dec):** region **ap-southeast-2 (Sydney)**, fixed by the event account · solo builder, 25+ hours available · AWS account, CLI login and
Bedrock access ready · deployed on AWS (SAM: Lambda + HTTP API + DynamoDB, Amplify Hosting)
· Python/FastAPI backend + Next.js/Tailwind frontend · full scope including AI intake.

---

## 1. What judges score (and what we show for each)

Judges score only the submitted repo, write-up and a video under 3 minutes. There is no live demo.
If the video doesn't show it, it doesn't count.

| Criterion | Our proof in the video / repo |
|---|---|
| Idea & impact | One organizer, 120 blankets vs 150 needed → the shortage is visible, not hidden |
| AWS integration | DynamoDB **transactions** + Lambda + API Gateway + Amplify Hosting + Bedrock, all deployed with **one SAM template** |
| Design & usability | One obvious next action per screen, disabled-while-pending buttons, clear 409 messages |
| Execution | Uninterrupted donation → plan → approve → claim → collect → deliver flow, on the deployed URL |
| Demo video | Split screen: two volunteers click "Claim" at once → exactly one wins, and the balances reconcile |

**Thesis in one line:** *the AI can draft, but only a validated, conditional DynamoDB transaction can change stock.*

---

## 2. Decisions that change or tighten the PDF

| # | Decision | Why |
|---|---|---|
| D1 | **Deploy on AWS from Day 1**: FastAPI on **Lambda** (Mangum adapter) behind **API Gateway HTTP API**, Next.js **static export** on **Amplify Hosting** | The brief names Amplify/Lambda/DynamoDB. A deployed walking skeleton on Day 1 means no deployment surprise on Sunday. Same FastAPI code runs locally with `uvicorn`. |
| D2 | **Infrastructure as code: one AWS SAM `template.yaml`** (tables, function, API, IAM least-privilege) | A reproducible `sam deploy` is a strong engineering signal and makes cleanup trivial. |
| D3 | **Claude Haiku 5.5 on Bedrock** (official Anthropic Python SDK Bedrock client, structured output against a strict schema) for extraction, with no Strands | One small read-only extraction call doesn't need an agent framework or a large model. Haiku is fast enough to stay well inside the API timeout and looks good on video. Model ID comes from config (`BEDROCK_MODEL_ID`). If Haiku fails our sample messages, the fallback is Sonnet 5.5. |
| D4 | **Four tables, as in the PDF**, plus **one GSI**: `tasks` by `status` | Simple to explain. Cross-table `TransactWriteItems` works. The GSI shows access-pattern thinking without single-table complexity. |
| D5 | **Polling (5 s)** on Tasks and Dashboard, with no WebSockets or AppSync | Time-tested. It is enough to show "a shelter's need changed mid-route". |
| D6 | **Demand reduction UX**: reductions below `reserved + delivered` are rejected with an actionable 409 that offers **"Cancel unclaimed task(s) for this request"** | Turns the brief's "needs change mid-route" problem into a visible, safe workflow. In-flight (claimed/collected) goods are never silently released. |
| D7 | **Test layers:** pure allocator unit tests → service tests on **moto** (it supports conditional writes and transactions) → **real-DynamoDB concurrency harness** against the deployed API | Unit and mock tests prove the logic. Only the real run proves concurrency, and its JSON output is committed as evidence. |
| D8 | **Demo personas, no auth**, plus a protected `POST /admin/reset` (shared demo key) that reseeds synthetic data | Public URL stays demo-able; auth is explicitly out of scope and documented as such. |
| D9 | **Fixed synthetic catalog**: items blanket/jacket/sweater, points Central/North, shelters A/B/C | Strict validation and a repeatable demo (decided 17 Dec). |
| D10 | **Roles enforced from Milestone B** via `X-Actor: organizer:<id>` or `volunteer:<id>`; every receipt records the actor | Demo personas, not production auth. |
| D11 | **Donations and Requests screens ship with Milestone B**, not all on Saturday | Lowers Saturday risk; real data is clickable on AWS early. |
| D12 | **One lot per confirmed donation row** | Keeps provenance; the allocator and the audit log can name the exact lot. |
| D13 | **Planner lot order: oldest donation first** (FIFO by `created_at`, ties by lot ID) | Explainable and still deterministic. |
| D14 | **Preferred point is a preference**: use it first, then fall back to other points; such lines are flagged | Matches the PDF; avoids artificial shortages. |
| D15 | **Approve one line, plus "Approve all"**: repeat (re-plan, then approve the top line); each line is its own atomic transaction; stops at the first conflict | Same guarantees, faster demo; never approves from a stale plan. |
| D16 | **Lot guard is `available_qty >= q`** (not the lot version); the request keeps the strict version check | Two approvals from one big lot both succeed when stock suffices; over-reservation stays impossible. |
| D17 | **Volunteers may release their own claim** (CLAIMED → OPEN) before pickup; stock stays reserved | Realistic; avoids stuck claims without organizer action. |
| D18 | **Organizer can redirect an in-flight task** (CLAIMED or COLLECTED) to another request for the same item with enough remaining need; one transaction moves the reservation | Directly answers "a shelter's needs change mid-route" without silently releasing collected goods. |
| D19 | **Race test button** on the Tasks page: simultaneous claims from several personas; shows one winner | Makes the core guarantee visible on video. |
| D20 | **Concurrency harness runs against the live AWS API** (20+ trials); results committed as evidence | Mocks cannot prove concurrency safety. |

Everything else in the PDF stands: the invariants, the transaction contracts (§6), the API contract (§7), the test plan T01–T12, and the hard-stop rules.

---

## 3. Architecture

```
Browser (Next.js static, Tailwind)  ── Amplify Hosting
        │  HTTPS JSON /api/v1  (Idempotency-Key, X-Actor)
        ▼
API Gateway HTTP API ──► Lambda (Python 3.12, arm64)
                          FastAPI + Pydantic  (Mangum)
                          ├─ routers/        HTTP ↔ domain errors (422/404/409/503)
                          ├─ services/       donation, request, plan, task
                          ├─ domain/allocator.py   PURE, deterministic, no I/O
                          ├─ ai/extractor.py       Bedrock Converse → draft only
                          └─ repo/dynamo.py        Boto3, TransactWriteItems
                                   │
                                   ▼
                  DynamoDB (on-demand): inventory | requests | tasks(+GSI status) | operations
```

**Invariants (checked in tests and by `GET /dashboard` self-check):**
```
lot:     accepted = available + reserved + delivered      (all >= 0)
request: remaining = requested - reserved - delivered      (>= 0)
Σ open/claimed/collected task qty == Σ reserved ; Σ delivered task qty == Σ delivered
```

**Idempotency pattern.** Every mutation is one `TransactWriteItems` call that includes
`Put operations/{Idempotency-Key}` with `attribute_not_exists`. On
`TransactionCanceledException` we read `CancellationReasons`:
- If the receipt condition failed, it is a replay. Return the stored result if the payload hash matches, else 409.
- If a business condition failed, return 409 with a specific reason (`TASK_ALREADY_CLAIMED`, `STALE_VERSION`, `INSUFFICIENT_STOCK`).

---

## 4. Repository layout

```
backend/
  app/{main.py, config.py, schemas.py, errors.py}
  app/domain/allocator.py
  app/services/{donations.py, requests.py, plans.py, tasks.py}
  app/repo/{base.py, dynamo.py}
  app/ai/extractor.py
  app/routers/*.py
  tests/{unit, service}/
  pyproject.toml
frontend/            Next.js (output: 'export'), typed API client, 5 screens
template.yaml        SAM: 4 tables + GSI, Lambda, HTTP API, IAM (repo root)
amplify.yml          Amplify Hosting build for frontend/
scripts/{seed.py, concurrency_harness.py}
docs/{PLAN.md, ARCHITECTURE.md, EVIDENCE.md, DEMO_SCRIPT.md}
.env.example  Makefile  README.md
```

---

## 5. Milestones and gates (IST)

Each gate must pass before the next milestone starts. Commit at every gate, because the
rules expect meaningful timestamped commits.

| When | Milestone | Gate (must be true) |
|---|---|---|
| **Thu 17** | **A. Foundation + walking skeleton.** Repo, FastAPI `/health`, SAM template with 4 tables, `sam deploy`, Next.js shell on Amplify | Deployed URL shows `/health` reading a real DynamoDB table |
| Thu 17 (late) | **B. Intake + requests.** Schemas, repo layer, `POST /donations/confirm`, `GET /inventory`, requests CRUD with version | A donation persists in AWS; invalid qty/type → 422 with no write |
| Fri 18 AM | **C. Allocator + approve.** Pure planner (T02), `POST /plans`, atomic approve with receipt (T03, T09) | 120/150 → 120 proposed / 30 short; stale approve → 409 |
| Fri 18 PM | **D. Task lifecycle + concurrency.** Claim/collect/deliver/cancel (T05–T08), harness ×20 on deployed API | 20/20 trials: exactly one winner, zero invariant violations, evidence committed |
| Sat 19 AM | **E. UI.** Dashboard, Donations, Requests & Planner, Volunteer Tasks, Audit, all wired to the live API | Full organizer→volunteer flow works in the browser on the Amplify URL |
| Sat 19 PM | **F. AI intake.** Bedrock extractor + validation + manual fallback (T10) | Prompt-injection / malformed / timeout → no stock change. **Feature freeze 20:00.** |
| Sun 20 AM | **G. Release.** README, EVIDENCE.md, limitations, seed/reset, rehearsal, backup take | Clean clone → setup steps work as written |
| Sun 20 PM | Record final <3 min video, write-up, **submit by 21:00 IST** | Links verified in a signed-out browser |

**Cut order if behind:** P2 items → AI intake (manual entry stays) → Audit screen polish → Amplify (fall back to the local frontend calling the deployed API).
**Never cut:** transactions, the concurrency evidence, invariant checks.

---

## 6. Demo script (2:50)

| t | Show |
|---|---|
| 0:00 | Problem: one organizer, scarce blankets, double pickups, shelter needs that keep changing |
| 0:20 | Paste a messy donation text → AI draft → organizer edits → confirm → stock appears (DynamoDB) |
| 0:50 | Three shelters need 150 against 120 in stock → the plan shows a **30-unit shortage** → approve the urgent line |
| 1:25 | **Split screen: two volunteers claim at once → one ✓, one 409.** Collect → deliver → balances reconcile |
| 2:05 | Shelter C changes 50→70 → replan; the stale approve gets a 409; the in-flight task stays untouched |
| 2:35 | Architecture slide (SAM, Lambda, DynamoDB transactions, Bedrock), test counts, harness result, one honest limitation |

---

## 7. What only you can do (AWS account)

1. Event check-in and confirm the deadline on the submission form.
2. AWS: pick one region where Bedrock is available to you, set a budget alert, and create a **non-root** IAM identity. Configure `aws configure sso` (or a named profile) and verify with `aws sts get-caller-identity`.
3. Install the SAM CLI. Request Bedrock model access for one small model (time-box: 45 min).
4. Run `sam deploy` and the concurrency harness from your machine. The cloud build container has no AWS credentials, and keys must never be pasted into chat or committed.
