# ❄️ WarmChain AI

**Turn a pile of donated blankets and jackets into confirmed, tracked deliveries to various  winter shelters.**

Built for **AWS Winter Hacks 2026** (brief: *Blanket Run*). The hard part of the brief is keeping stock
accurate when two volunteers claim the same bundle, or a shelter's needs change mid-route.
WarmChain solves it with **conditional DynamoDB transactions**: an AI model may *draft* a donation, but only a
validated, version-checked transaction can change stock.

> Status: **feature complete** (Milestones A–F). Remaining: release polish, the demo video and the write-up.

## Architecture

```
Browser (Next.js static export, Tailwind)  ── AWS Amplify Hosting
        │  HTTPS JSON /api/v1
        ▼
Amazon API Gateway (HTTP API) ──► AWS Lambda (Python 3.13, arm64)
                                   FastAPI + Pydantic (via Mangum)
                                   ├─ domain/    pure, deterministic allocator
                                   ├─ services/  donations, requests, plans, tasks
                                   ├─ ai/        Amazon Bedrock (Claude Haiku 5.5): draft only
                                   └─ repo/      Boto3, TransactWriteItems
                                          │
                                          ▼
              Amazon DynamoDB (on-demand): inventory · requests · tasks (+status GSI) · operations
```

All infrastructure is defined in one AWS SAM template ([`template.yaml`](template.yaml)) in **ap-southeast-2**.

## Repository layout

| Path | What it is |
|---|---|
| `backend/app/` | FastAPI app (`main.py`), config, error envelope, routers, repository layer |
| `backend/tests/` | Unit + service tests (DynamoDB mocked with moto; never touch AWS) |
| `frontend/` | Next.js (App Router, static export) + Tailwind |
| `template.yaml`, `samconfig.toml` | AWS SAM: 4 tables, Lambda, HTTP API, least-privilege IAM |
| `amplify.yml` | Amplify Hosting build for `frontend/` |
| `scripts/` | Local-development helpers |
| `docs/PLAN.md` | Requirements, decisions, milestones |

## Prerequisites

- Python **3.13**, Node **22**, npm
- AWS CLI v2 with a named profile for the event account, and the AWS SAM CLI
- Never commit credentials: the app reads them from your AWS profile (locally) or its IAM role (on Lambda)

## Run the tests

```bash
make setup
```

```bash
make test
```

## Deploy the backend to AWS

```bash
aws sts get-caller-identity --profile warmchain
```

```bash
AWS_PROFILE=warmchain make deploy
```

`sam deploy` creates the stack `warmchain-dev` and prints `HealthUrl` and `ApiBaseUrl`. Open `HealthUrl`.
All four tables should read `ACTIVE` with `"endpoint": "aws"`. If you don't have Python 3.13 locally, run
`sam build --use-container` first.

## Deploy the frontend (Amplify Hosting)

1. Amplify console → **Create new app** → GitHub → this repository and branch. Amplify detects `amplify.yml`
   (monorepo, app root `frontend`).
2. Add the environment variable `NEXT_PUBLIC_API_BASE_URL` = the `ApiBaseUrl` stack output, and deploy.
3. Optional hardening: redeploy the API with `CorsOrigins` set to the Amplify URL:

```bash
sam deploy --parameter-overrides Stage=dev CorsOrigins=https://main.example.amplifyapp.com
```

## AI donation intake (Amazon Bedrock)

Paste a message such as *"Central received 35 blankets, 12 jackets and 18 sweaters. Someone may bring more tomorrow."*
and Claude (Haiku 5.5 on Bedrock, JSON-schema constrained output) drafts editable rows. The model **cannot write**:
its output is re-validated (closed item list, whole quantities 1–10,000), uncertain points are flagged for the
organizer, future or vague amounts become warnings, and only the organizer's normal `POST /donations/confirm`
changes stock. The message is wrapped as untrusted data. Timeouts, refusals and malformed output return
`503 AI_UNAVAILABLE`, and manual entry always works. Enable it by deploying with `BedrockModelId=<model or
inference-profile ID enabled in your Bedrock console>`.

## Demo reset

`POST /admin/reset` wipes all four tables and loads a clean synthetic scenario: 120 blankets at Central Hall
against 150 needed by three shelters (60 urgent, 40 high, 50 normal), plus jackets and sweaters at North Depot.
Seeding goes through the normal services, so every record has a receipt and balances reconcile.

It is **disabled unless a demo key is configured**. Set one once at deploy time (12+ characters, your choice,
never committed). Later plain `sam deploy` runs keep the previous value.

```bash
sam deploy --parameter-overrides Stage=dev DemoResetKey=<choose-a-long-key>
```

Then reset from the Dashboard (**Demo controls…**), or from a terminal:

```bash
python scripts/reset_demo.py <ApiBaseUrl>
```

## Run locally against real AWS tables

```bash
cp .env.example .env
```

```bash
make api
```

```bash
cp frontend/.env.example frontend/.env.local && make web
```

Then open http://localhost:3000.

**Offline (no AWS):** run `make local-db`, then in another terminal run
`DYNAMODB_ENDPOINT_URL=http://localhost:8001 make local-tables`, and start the API with the same variable.
The health check reports `"endpoint": "local"`, so a mock is never presented as AWS.

## API

Base path `/api/v1`; interactive docs at `/api/v1/docs`. Errors always use one envelope:
`{"error": {"code", "message", "details"}}` with 422 validation, 404 not found, 409 conflict, and 503 transient.

| Endpoint | Status |
|---|---|
| `GET /health` | ✅ Real DynamoDB table status; AI configuration reported, not called |
| `GET /catalog` | ✅ Fixed synthetic item types, collection points, shelters, priorities |
| `POST /donations/parse` | ✅ Claude on Amazon Bedrock drafts rows from a free-text message; **read-only**, re-validated, 503 + manual fallback on any failure |
| `POST /donations/confirm` | ✅ One lot per row; all rows + receipt in one transaction (organizer) |
| `GET /inventory` | ✅ Lots + totals by item and point, aggregated from lot records |
| `POST /requests`, `GET /requests[/{id}]` | ✅ Create (organizer); list in allocation order |
| `PATCH /requests/{id}` | ✅ `expected_version` required; never below reserved + delivered |
| `POST /plans` | ✅ Deterministic allocation preview with shortages; writes nothing |
| `POST /allocations/approve` | ✅ One transaction: lot available→reserved, request reserved, one OPEN task, receipt |
| `GET /tasks` | ✅ Delivery tasks; `?status=` served by the status GSI |
| `POST /tasks/{id}/claim` | ✅ OPEN → CLAIMED; exactly one concurrent claim wins, others get 409 `TASK_ALREADY_CLAIMED` |
| `POST /tasks/{id}/release` | ✅ Volunteer returns their own claim before pickup; stock stays reserved |
| `POST /tasks/{id}/collect`, `/deliver` | ✅ Deliver moves reserved → delivered on lot and request in one transaction |
| `POST /tasks/{id}/cancel` | ✅ Organizer, before pickup only; reserved → available |
| `POST /tasks/{id}/redirect` | ✅ Organizer moves an in-flight task to another shelter that still needs the same item |
| `GET /integrity` | ✅ Recomputes every balance invariant from stored records |
| `POST /admin/reset` | ✅ Demo-key protected wipe and reseed (disabled without a key) |
| `GET /dashboard` | ✅ Stock and demand per item, units short after planning, tasks by status, integrity, recent activity |
| `GET /audit` | ✅ Receipts newest first, filter by action / actor / record ID, paginated |

## Proving concurrency safety

```bash
python scripts/concurrency_harness.py <ApiBaseUrl> --trials 20 --out docs/evidence/concurrency.json
```

Each trial fires two claims for one task, and two approvals for one last unit, at the same instant (threads released by a
barrier). It then checks what was persisted: exactly one winner, the stored owner is the winner, the lot never goes
negative, and `GET /integrity` reports zero violations.

**Every change** needs two headers: `X-Actor` (a demo persona such as `organizer:demo` or `volunteer:v1`) and
`Idempotency-Key` (a UUID per intended action). The change and its receipt commit in one DynamoDB transaction.
Retrying with the same key and payload returns the original result (header `Idempotent-Replayed: true`) without
applying it twice; the same key with a different payload is a 409.

## AI tools used

This project is built with AI coding assistance (Claude Code). Every design decision, test result and claim
in this README is reviewed by the author.
