# ❄️ WarmChain AI

**Turn a pile of donated blankets and jackets into confirmed, tracked deliveries to winter shelters.**

Built for **AWS Winter Hacks 2026** (brief: *Blanket Run*). The hard part of the brief is keeping stock
accurate when two volunteers claim the same bundle, or a shelter's needs change mid-route.
WarmChain solves it with **conditional DynamoDB transactions**: an AI model may *draft* a donation, but only a
validated, version-checked transaction can change stock.

> Status: **Milestone A (foundation)**. The deployable skeleton is done; the workflow is being built milestone by
> milestone (see [`docs/PLAN.md`](docs/PLAN.md)).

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
| `GET /health` | ✅ real DynamoDB table status; AI configuration reported, not called |
| Donations, inventory, requests, plans, approvals, tasks, dashboard, audit | Milestones B–E |

## AI tools used

This project is built with AI coding assistance (Claude Code). Every design decision, test result and claim
in this README is reviewed by the author.
