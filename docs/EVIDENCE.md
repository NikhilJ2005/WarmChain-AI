# Evidence log

Actual results only, recorded as they happen. No invented metrics; account
identifiers are omitted.

## 2026-12-17: first AWS deployment (Milestone A gate)

- `sam build` (Windows host, python3.13 arm64 target) → `sam deploy` created stack
  `warmchain-dev` in **ap-southeast-2**: 4 DynamoDB tables, IAM role, Lambda function,
  HTTP API + stage, Lambda permission, log group. Final status `CREATE_COMPLETE`.
- `GET /api/v1/health` on the deployed API, checked from two places (the author's
  browser and an independent client): **HTTP 200**, `"status": "ok"`,
  `"database.endpoint": "aws"`, all four tables `ACTIVE`; AI reported as not
  configured (not called).
- Observed latency from the independent (non-Australian) client: ~0.9 s per health
  call. Health makes four `DescribeTable` calls; this is not a performance claim.

Gate status: **passed**. The deployed API reads real DynamoDB tables in AWS (not mock-only).

## 2026-12-17: Milestone B (local, moto-backed DynamoDB)

- Backend tests: **43 passed** (`make test`): valid/invalid intake (T01, 10 invalid-row cases incl.
  0, -5, 1.5, "35", true, unknown item/point, extra field; none write anything), duplicate retry (T06:
  same key replays, different payload 409), demand edits (T09: stale version 409, reduction below
  reserved + delivered 409 with the minimum), runner races (same-key race answered from the winner's
  receipt, bounded retry on TransactionConflict, unexpected cancellation → 503).
- Browser run (Playwright, static build → local API → moto server): fractional quantity blocked in the
  UI; 120 blankets + 12 jackets confirmed in one transaction; requests A urgent 60 / B high 40 / C
  normal 50 listed A, B, C (total 150); C edited 50→70; a concurrent edit made the UI's save fail with
  `STALE_VERSION`; volunteer persona cannot add. Final store: 2 lots, 3 requests, **6 receipts**
  (1 donation, 3 creates, 2 successful edits). The rejected stale edit left no receipt.
- Not yet run against AWS: redeploy (`sam build`, `sam deploy`) and repeat on the live API.

## 2026-12-17: Milestone B on AWS (live API, ap-southeast-2)

- Redeployed with `sam build` and `sam deploy`. `python scripts/smoke_live.py <ApiBaseUrl>`: **12/12 checks passed** against
  real DynamoDB: health `endpoint: aws`; fractional quantity 422; volunteer 403; donation 201; same key
  replayed (`Idempotent-Replayed: true`) not reapplied; same key + different payload 409; stock grew by
  exactly 1 across three attempts; request created; versioned edit to v2; stale edit 409 `STALE_VERSION`
  and wrote nothing.
- Synthetic data left on the dev stack: two 1-unit sweater lots tagged `smoke-test` (an earlier run of
  the script was cut short after its donation step) and one 2-unit request for shelter C. Cleared by
  the demo reset in Milestone G.
- Observed from the independent non-Australian client: ~0.7–1.1 s per call (cross-continent round
  trips plus a receipt read and a transaction). Not a performance claim.
