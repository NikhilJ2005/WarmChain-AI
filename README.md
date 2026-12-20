# ❄️ WarmChain AI

**Turn a pile of donated blankets and jackets into confirmed, tracked deliveries to winter shelters, without
ever double-counting a blanket.**

Built for **AWS Winter Hacks 2026** (brief: *Blanket Run*).

> 🎥 **Demo video:** _link added at submission_ · 🌐 **Live app:** _Amplify URL added at submission_
>
> All shelters, volunteers and donations in this project are **synthetic**.

---

## The problem

One volunteer organizer, one winter night. Donations arrive at two collection points, three shelters ask for
blankets, and volunteers pick up bundles to deliver. Done with group chats and spreadsheets:

- **Two volunteers claim the same bundle.** One drives across town for nothing, and another shelter waits.
- **Stock goes wrong.** The same 60 blankets get promised twice, or counts drift until nobody trusts them.
- **A shelter's needs change mid-route.** Goods already in a car have nowhere sensible to go.

The brief names exactly these as **the hard part**. WarmChain is built around solving them, and **proving** it.

## What WarmChain does

| Step | Who | What happens |
|---|---|---|
| 1. Record donations | Organizer | Type rows, or **paste a message and let Claude (on Amazon Bedrock) draft them** for review |
| 2. Collect demand | Organizer | Shelters' requests with priority: urgent, high, normal |
| 3. Plan | Organizer | A deterministic planner shows who gets what, and **what is still short** (120 blankets vs 150 needed → 30 short) |
| 4. Approve | Organizer | One click reserves stock and opens a delivery task, **in one atomic transaction** |
| 5. Deliver | Volunteers | Claim → collect → deliver. **Only one volunteer can ever win a claim** |
| 6. Trust | Everyone | Live dashboard, a "balances reconcile" check, and an audit log of every change |

<p>
  <img src="docs/screenshots/dashboard.png" width="49%" alt="Dashboard: stock per item, 30 short, delivery pipeline, recent activity">
  <img src="docs/screenshots/planner.png" width="49%" alt="Allocation plan: 120 available, 150 needed, 30 short">
</p>

## The hard part, solved and proven

Every state change is **one DynamoDB `TransactWriteItems`** whose items carry **conditions**. If any condition
fails, nothing is written.

| Situation | Guard inside the transaction | Result |
|---|---|---|
| Two volunteers claim one bundle | `status = OPEN AND version = :v AND attribute_not_exists(volunteer_id)` | Exactly one wins; the other gets **409 "Already taken by v1"** |
| Two approvals race for the last blanket | `available_qty >= :q` on the lot | Exactly one reservation; stock **never goes negative** |
| Shelter changes demand after a plan was made | `version = :expected` on the request | **409 `STALE_PLAN`**; the plan refreshes |
| Shelter's need drops while goods are in a car | Organizer **redirects** the task; the reservation moves in one transaction | Collected goods are never silently released |
| Network retry, double click | Receipt `Put … attribute_not_exists(operation_id)` in the **same** transaction | Replayed, **never applied twice** |

**Proof on real AWS** (deployed API and real DynamoDB in `ap-southeast-2`;
[raw results](docs/evidence/)):

| Race, 20 trials each | Result |
|---|---|
| Two volunteers claim the same task at the same instant (start spread median 0.6 ms) | **20/20**: exactly one winner, stored owner = winner. Winners split 9 / 11, so neither side is favoured |
| Two approvals for the last unit | **20/20**: exactly one reservation, never negative |
| Balance invariants afterwards (43 lots, 40 tasks) | **0 violations** |

<p>
  <img src="docs/screenshots/claim-conflict.png" width="49%" alt="Volunteer 2 sees: Already taken, this task is claimed by v1">
  <img src="docs/screenshots/race-test.png" width="49%" alt="Race test: 5 volunteers, exactly one winner, four 409s">
</p>

## AI that drafts, never decides

Paste *"Central received 35 blankets, 12 jackets and 18 sweaters. Someone may bring more tomorrow."* and
a model on **Amazon Bedrock** drafts editable rows: Claude Haiku 5.5 (Anthropic SDK) or
**Amazon Nova Lite** (Bedrock Converse API), chosen by the `BedrockModelId` deploy parameter. Vague or future amounts become warnings, unsupported
items are listed, and a missing collection point must be chosen by the organizer.

- **Read-only:** the parse endpoint has no write path. Only the organizer's normal, validated confirm changes stock.
- **Untrusted input:** the message is wrapped as data; output is JSON-schema constrained, then re-validated.
- **Fails safe:** a timeout, refusal or malformed answer returns `503 AI_UNAVAILABLE`, and manual entry always works.
- **Provider fallback chain:** Amazon Bedrock first (IAM role, no API keys); if Bedrock is unavailable, an optional
  fallback provider (Google Gemini, key passed as a hidden NoEcho deploy parameter); if both fail, manual entry.
  The draft says which provider produced it.

> **Status on the hackathon account:** the integration is built and tested (stubbed model in tests; the real Bedrock
> request path exercised end to end), but this new AWS account currently gets `Operation not allowed` from Bedrock
> for **every** model (Claude and Amazon Nova), consistent with account verification still in progress. The app
> handles it exactly as designed: `503 AI_UNAVAILABLE`, nothing written, manual entry works. Once Bedrock access is
> granted, it works with no code change (`BedrockModelId=apac.amazon.nova-lite-v1:0` is already configured).

<img src="docs/screenshots/ai-intake.png" width="70%" alt="AI draft: 3 rows, warnings, collection point to choose">

## Architecture

```
Browser (Next.js static export + Tailwind) ── AWS Amplify Hosting
        │  HTTPS JSON /api/v1  (X-Actor persona, Idempotency-Key)
        ▼
Amazon API Gateway (HTTP API) ──► AWS Lambda (Python 3.13, arm64): FastAPI + Pydantic
                                   ├─ domain/   pure deterministic allocator + invariant checker
                                   ├─ services/ donations, requests, plans, approvals, task lifecycle
                                   ├─ ai/       Claude on Amazon Bedrock (draft only)
                                   └─ repo/     Boto3: conditional TransactWriteItems
                                          ▼
          Amazon DynamoDB (on-demand): inventory · requests · tasks (+ status GSI) · operations (receipts)
```

| AWS service | Why it is here |
|---|---|
| **DynamoDB** | Conditional writes and multi-item transactions make the "one winner" guarantee a database property, not app luck |
| **Lambda + API Gateway (HTTP API)** | Serverless API; real concurrent requests hit separate Lambda instances, so the race tests are genuine |
| **Amazon Bedrock** | Donation drafting (Claude or Amazon Nova via the Converse API), called through the Lambda's IAM role (no API keys to manage) |
| **AWS SAM** | One `template.yaml`: 4 tables, GSI, Lambda, API, least-privilege IAM. One command deploys or deletes it all |
| **Amplify Hosting** | Static frontend built from `main` on every merge |

## Engineering decisions worth asking about

1. **Receipts instead of request tokens.** Each mutation writes its receipt in the same transaction, so a retry of
   an unknown outcome fails on the receipt and returns the stored result. DynamoDB's `ClientRequestToken` was
   deliberately not used: rebuilt retries (new timestamps) would be wrongly rejected within its 10-minute window.
2. **Lot guard is "enough stock", request guard is "exact version".** Two approvals from one large lot both
   succeed; demand edits still make old plans stale.
3. **Pure planner.** Priority → age → ID; oldest donation first; preferred point first. 300 randomized property
   tests check no over-allocation, no over-fill, and order independence.
4. **Nothing is a separately stored total.** The dashboard and `/integrity` recompute from records, and the
   invariant `accepted = available + reserved + delivered` (plus task ↔ counter reconciliation) is checked live.
5. **The audit trail can't lie.** The receipt commits with the change; failed attempts leave no entry (tested).

## Testing and evidence

- **98 automated tests** (pytest + moto), run in GitHub Actions on every push with `cfn-lint` and frontend
  lint/typecheck/build. They cover the plan's T01–T11: invalid input writes nothing, deterministic planning,
  reservations, competing approvals, claims, duplicate retries, state transitions, cancel, demand edits, AI
  failures and prompt injection, and the audit.
- **Live AWS:** `scripts/smoke_live.py` (12 checks) and `scripts/concurrency_harness.py` (barrier-synchronised races).
- Every result, including what was **not** proven where, is logged in [`docs/EVIDENCE.md`](docs/EVIDENCE.md).

<img src="docs/screenshots/audit.png" width="70%" alt="Audit log: one task's full history, Approved, Claimed, Collected, Delivered">

## Run it

**Prerequisites:** Python 3.13, Node 22, AWS CLI v2 + SAM CLI, and an AWS login (`aws login`). No credentials are
ever stored in the repo.

```bash
sam build
```

```bash
sam deploy --parameter-overrides "Stage=dev DemoResetKey=<12+ chars> BedrockModelId=global.anthropic.claude-haiku-5-5"
```

`sam deploy` prints `ApiBaseUrl` and `HealthUrl`. Then load the demo scenario (120 blankets vs 150 needed):

```bash
python scripts/reset_demo.py <ApiBaseUrl>
```

**Frontend:** connect the repo in **Amplify Hosting** (monorepo root `frontend`, build from `amplify.yml`) with
the environment variable `NEXT_PUBLIC_API_BASE_URL=<ApiBaseUrl>`. Or run it locally: in `frontend/`, write that
line to `.env.local`, then `npm install` and `npm run dev`.

**Tests** (no AWS needed): `make setup` then `make test`. **Live checks:** `python scripts/smoke_live.py <ApiBaseUrl>`
and `python scripts/concurrency_harness.py <ApiBaseUrl> --trials 20` (both add synthetic data; reset afterwards).

**Demo reset** (`POST /admin/reset`) is disabled unless `DemoResetKey` is set. It can also be triggered from the
Dashboard's *Demo controls*.

## API (base `/api/v1`)

| Endpoint | Purpose |
|---|---|
| `GET /health`, `GET /integrity` | Real table status; every balance invariant recomputed |
| `GET /catalog`, `GET /dashboard`, `GET /audit` | Dropdown data; aggregates; receipts newest first (filterable) |
| `POST /donations/parse` | AI draft from text (organizer, read-only) |
| `POST /donations/confirm`, `GET /inventory` | One lot per row, all rows atomic; stock with totals |
| `POST /requests`, `GET /requests[/{id}]`, `PATCH /requests/{id}` | Demand in allocation order; versioned edits, never below reserved + delivered |
| `POST /plans`, `POST /allocations/approve` | Preview (writes nothing); atomic approval → OPEN task |
| `GET /tasks[/{id}]`, `POST /tasks/{id}/claim · release · collect · deliver · cancel · redirect` | Volunteer lifecycle |
| `POST /admin/reset` | Demo-key protected wipe and reseed |

Every change needs `X-Actor` (`organizer:<id>` or `volunteer:<id>`) and an `Idempotency-Key` (UUID). Errors use
one envelope, `{"error": {"code", "message", "details"}}`: 422 validation, 404, 409 conflict, 503 transient.
Interactive docs are at `/api/v1/docs`.

## Limitations (honest)

- **Personas are not authentication.** Production would use Amazon Cognito with role claims.
- **Reads use bounded scans** (fine for one organizer's data). At scale: access-pattern indexes, and receipts
  streamed to an analytics store for the audit.
- **The planner is a priority-based feasible allocator**, not a global optimiser (no routing or fairness balancing).
- **One workspace, one region**, and synthetic data only. No real beneficiary information is stored.
- **Bedrock is blocked on the hackathon account.** It answers `Operation not allowed` for every model we tried
  (Claude Haiku 5.5, Amazon Nova Lite, and in the Bedrock Playground itself), consistent with new-account
  verification still pending. The app therefore drafts with the **Gemini fallback**, and still degrades safely to
  manual entry if that fails. Once Bedrock access is granted it becomes the primary provider again, with no code change.
- The fallback provider needs one external API key, stored as a NoEcho stack parameter (visible to account admins
  in the Lambda configuration). Production would use AWS Secrets Manager with rotation.
- The configured `apac.` Nova inference profile may serve requests from other Asia-Pacific regions; a single-region
  model would be used where strict data residency matters.

## Repository layout

| Path | Contents |
|---|---|
| `backend/app/domain/` | `allocator.py` (pure planner), `invariants.py`, `catalog.py` |
| `backend/app/services/` | `operations.py` (idempotent atomic runner), donations, requests, allocations, task_actions, dashboard, audit, demo |
| `backend/app/ai/extractor.py` | Bedrock draft extraction and validation |
| `backend/tests/` | 98 unit and service tests |
| `frontend/` | Next.js screens: Dashboard, Donations, Requests & planner, Volunteer tasks, Audit |
| `template.yaml`, `amplify.yml` | Infrastructure as code; frontend build |
| `scripts/` | Smoke test, concurrency harness, demo reset |
| `docs/` | `PLAN.md` (decisions D1–D20), `EVIDENCE.md`, `DEMO_SCRIPT.md`, `SUBMISSION.md` |

## Built with AI assistance

Implemented with **Claude Code** as a coding partner. Scope, decisions D1–D20, AWS deployment and review were the
author's; every milestone was reviewed and merged through pull requests. Third-party: FastAPI, Pydantic,
Mangum, Boto3, the Anthropic Python SDK, Next.js, Tailwind CSS, moto, pytest.
