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
