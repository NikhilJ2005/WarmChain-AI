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

## 2026-12-17: Milestone C (local, moto-backed DynamoDB)

- Backend tests: **68 passed**. Planner (T02): PDF scenario 120 vs 60/40/50 gives 60/40/20 and 30 short;
  shuffled inputs give an identical plan; item mismatch never allocates; **300 randomized scenarios** check
  no lot over-allocated, no request over-filled, items always match, planned + unmet = need.
  Approvals (T03, T04): available moves to reserved and exactly one OPEN task; replay does not double
  reserve; stale plan after a demand edit gives 409 `STALE_PLAN`; a competing approval for exhausted
  stock gives 409 `INSUFFICIENT_STOCK` with no over-reservation; two approvals from one large lot both
  succeed. The invariant checker reports **zero violations** after every approval scenario.
- Browser run: plan showed 120 available / 150 needed / 30 short; approved the urgent line; a demand
  edit made the next approval fail with `STALE_PLAN` and the plan refreshed (now 50 short); Approve all
  approved 2 more lines. Final: lot 0 available / 120 reserved; tasks 60 + 40 + 20; **0 invariant violations**.

## 2026-12-17: Milestone D (local, moto-backed DynamoDB)

- Backend tests: **80 passed**: full lifecycle (reserved becomes delivered on lot and request), second claim
  from a stale view gives 409 `TASK_ALREADY_CLAIMED` with the owner unchanged (T05, sequential), invalid
  transitions rejected (T07), cancel before pickup restores stock exactly once and the cancelled task cannot
  be claimed (T08), release, redirect of a collected task when a shelter's need drops mid-route, redirect
  guards, and `/integrity` detecting a corrupted balance.
- Harness dry run against the local API (`database_endpoint: local`, **not** a concurrency proof):
  5/5 claim races and 5/5 approval races passed; integrity ok.
- Browser run with two volunteer windows: V1 claimed; V2 (stale view) clicking Claim on the same bundle saw
  "Already taken: this task is CLAIMED by v1"; V1 collected and delivered; race test 5 volunteers gave exactly
  1 winner; winner released; organizer cancelled an open task. Final integrity ok
  (DELIVERED 1, OPEN 1, CANCELLED 1).
- Bugs found by the browser run and fixed: a conflict message vanished when the task left the current filter
  (now page-level); the race-test "release" targeted the newly selected task (now remembers the raced task).
- **Pending:** redeploy, then run the harness against AWS (20 trials).

## 2026-12-17: Concurrency proof on AWS (live API, real DynamoDB, ap-southeast-2)

Command: `python scripts/concurrency_harness.py <ApiBaseUrl> --trials 20 --out docs/evidence/concurrency-aws-20261217T1307Z.json`
(target reported by /health: `database_endpoint: aws`, region `ap-southeast-2`, stage `dev`).

| Race | Trials | Passed | Outcome |
|---|---|---|---|
| Two volunteers claim one OPEN task at the same instant | 20 | **20** | Every trial: exactly one 200 and one 409 `TASK_ALREADY_CLAIMED`; stored owner = winner in 20/20. Winners split race-a 9 / race-b 11, so neither side is favoured by request order. |
| Two approvals for the last unit of a lot at the same instant | 20 | **20** | Every trial: exactly one 201 and one 409 `INSUFFICIENT_STOCK`; lot ends available 0 / reserved 1 every time (never negative, never double-reserved). |
| `GET /integrity` after all trials | n/a | **ok** | 0 violations across 43 lots, 5 requests, 40 tasks (whole dev table, including earlier data). |

- Requests in each pair were released by a thread barrier: start spread median 0.6 ms, max 1.6 ms.
- Observed client latency per claim from the non-Australian test client: median ~750 ms (cross-continent).
  Not a performance claim.
- Raw per-trial results: [`docs/evidence/concurrency-aws-20261217T1307Z.json`](evidence/concurrency-aws-20261217T1307Z.json).
- Live smoke test (`scripts/smoke_live.py`) also passed 12/12 on the Milestone D deployment.
- Synthetic data added: 40 one-unit jacket lots tagged `harness`, 2 large jacket requests, 40 tasks.
  It will be cleared by the demo reset (Milestone G).

## 2026-12-18: Milestone E (local, moto-backed DynamoDB)

- Backend tests: **90 passed**. Dashboard aggregates stay correct through approve, claim, collect and
  deliver and write nothing; the audit lists every committed change newest first with filters and
  pagination; a failed approval leaves no audit entry (T11).
- Browser run after a demo reset: the dashboard's next step read "units can be allocated" and blankets
  showed 30 short. Mid-demo (2 approvals, one delivery, one claim), blankets showed 120 = 20 available +
  40 reserved + 60 delivered, the pipeline showed 1 open / 1 claimed / 1 delivered with 40 units in
  transit, and the balance badge was green. The audit history of one task read
  Approved → Claimed → Collected → Delivered.

## 2026-12-19: Milestone F, AI intake (local; model replaced by a fake in tests)

- Backend tests: **98 passed**. T10: PDF example drafted into 3 rows and nothing written; unknown collection
  point flagged, impossible quantities dropped with warnings; malformed output (not JSON, unknown item,
  wrong shape) gives 503 `AI_UNAVAILABLE` and nothing written; timeout and unconfigured model give 503; a prompt
  injection asking to reset or add stock produced no rows and **no writes** (the endpoint has no write path);
  volunteer 403; 1000-character limit.
- Real Bedrock client path exercised with deliberately fake credentials: the request reached AWS and was
  rejected 403, which was handled as `AI_UNAVAILABLE` (request shape valid, failure path safe). **Not yet run
  against a real model**: pending deploy with `BedrockModelId`.
- Browser run (fake model): message gave 3 draft rows plus warnings; Confirm was blocked until the organizer
  chose the missing collection point; stock changed only after Confirm (35 blankets, 12 jackets, 18 sweaters).

## 2026-12-19: Final deploy verified on AWS (live API, read-only checks after the demo reset)

- Deploy succeeded after a fresh `aws login` (earlier attempts failed at CreateChangeSet with
  `S3 error: Access Denied` while CloudFormation read the uploaded template; a new login session fixed it).
- Demo reset removed 43 lots, 5 requests, 40 tasks and 111 receipts, then seeded 3 lots and 4 requests.
- Live checks: health `endpoint: aws`, AI configured; integrity ok (3 lots, 4 requests, 0 tasks); dashboard
  blankets 120 available / 150 needed / **30 short**; plan Riverside 60, Old Town 40 (+15 jackets), Eastgate 20,
  30 unmet; audit 6 entries.
- **AI parse on the live model returned Bedrock 400** and was handled safely: `503 AI_UNAVAILABLE`, manual entry
  offered, **nothing written** (lots unchanged). The cause is being diagnosed; follow-up fix: retry without
  structured-output options and surface Bedrock's reason (100 tests).

## 2026-12-19: Live Bedrock diagnosis

- With `au.anthropic.claude-haiku-5-5` (a profile the account lists), both the structured and the plain request
  returned **400 "Operation not allowed"**: an account-level restriction on this new account, not a request
  problem. Three live parse attempts (including "add 9999 blankets" injection) wrote **nothing**; integrity ok.
- Added an Amazon Nova path (Bedrock Converse API, forced tool call with the same schema, same re-validation),
  selected by the model ID. 103 tests pass.

## 2026-12-19: Robustness and security pass (no new features)

- Coverage: 95% → **96%** with tests for every invariant rule, transient DynamoDB errors, unexpected errors,
  AI stop reasons, the catalog and plan filters. **116 tests pass.**
- **Bug found and fixed:** a transient DynamoDB failure during a *read* (dashboard, inventory, request lists)
  surfaced as HTTP 500; it is now `503 SERVICE_UNAVAILABLE`. A catch-all handler returns the standard envelope
  for unexpected errors without leaking internals.
- Security: Python dependencies upgraded until `pip-audit` reports none; npm advisories triaged as build-time
  only (see `docs/SECURITY.md`); a secret scan of the full git history found nothing.
- **Full demo rehearsal** (`scripts/demo_rehearsal.js`) in a real browser on the upgraded backend: reset, AI draft
  → confirm, approve two lines, split-screen claim (v2 rejected "Already taken by v1"), deliver, race test (1 of 5
  wins), audit history Approved → Claimed → Collected → Delivered; integrity ok, zero page errors.
- **Live AWS regression** on the current deployment: smoke **12/12**, races **10/10** (5 claim + 5 approval),
  integrity ok; then reset to the clean demo data (3 lots, 4 requests, 0 tasks, balances reconcile).

## 2026-12-20: Chaos testing (model-based, moto)

- `tests/service/test_chaos.py` (in CI): 12 seeded sequences × 120 random steps of every operation by 2 organizers
  and 3 volunteers, mixing sensible next steps with chaos (stale versions, wrong roles, invalid input, tampered
  quantities, replays with the same and a different payload). After **every** step all invariants must hold and no
  response may be 5xx.
- Soak (`scripts/chaos_soak.py`), 40 × 200 = **8,000 steps**: 3,033 successful operations (637 approvals,
  432 claims, 168 collects, 139 deliveries, 324 cancels, 98 releases, 43 redirects, 316 donations, 461 requests),
  2,844 correct rejections (1,180 × 409, 1,103 × 403, 561 × 422), **0 server errors, 0 invariant violations**, every
  replay identical and not re-applied.

## 2026-12-20: Frontend resilience (real browser, injected network failures)

- **Bug found and fixed:** on a fresh Donations form, the first keystroke in Quantity was silently lost (typing "35"
  stored "5"). The blank row was recreated with a new id on every render (regression from the AI-draft change), so
  the first edit targeted a row that no longer existed. It is now created once; a regression check types "35" and
  asserts "35".
- `scripts/resilience_browser.js`, all passing: API down shows "Cannot reach the WarmChain API" on all 5 screens (no
  blank page); slow API + triple click locks the button and saves exactly one lot; **response lost after the server
  committed** → "Try again" reuses the same Idempotency-Key → replayed, no duplicate; 503 → message + safe retry;
  422 → field-level message; integrity ok afterwards; zero page errors.
- Full demo rehearsal re-run after the fix: all steps pass.

## 2026-12-20: Deploy of the hardened backend and Amazon Nova

- Deployed with `BedrockModelId=apac.amazon.nova-lite-v1:0`. Live smoke **12/12** on the upgraded stack (FastAPI 0.168 /
  Starlette 1.11 / Mangum 0.22); unknown route gives the 404 envelope.
- **Nova Lite also returns `ValidationException: Operation not allowed`** for every message (normal, tricky, injection).
  With Claude refused the same way, Bedrock is blocked for this account as a whole, consistent with the pending
  account verification first seen on CloudShell. All 5 attempts: 503 `AI_UNAVAILABLE`, **nothing written**,
  integrity ok.
- Reset to clean demo data afterwards (3 lots, 4 requests, 0 tasks).

## 2026-12-20: Bedrock blocked account-wide (Playground too); Gemini fallback added

- The Bedrock **Playground** (console, author's own login, a third provider's model) also returned
  `Error 400 Operation not allowed`, so the block is account-level, independent of the app and its IAM role.
- Added a provider chain: Bedrock first, then Google Gemini (REST, JSON-only output, same strict re-validation),
  then manual entry. The key travels in a header, never in the URL, and never appears in any API response (tested).
  The real Gemini request was sent with a fake key: Google rejected only the key ("API key not valid"), so the
  request format is accepted. **132 tests pass.**

## 2026-12-20: AI live on AWS via the fallback chain (Bedrock blocked → Gemini 3.8 Flash)

First live run: 3/5 answered; two harder messages exceeded the 12 s timeout. After the fix (22 s budget, light thinking),
**6/6 answered in 2.6–5.4 s**, all read-only (lots unchanged, integrity ok):

| Message | Draft |
|---|---|
| PDF example (35 blankets, 12 jackets, 18 sweaters; "more tomorrow") | 3 correct rows at Central; "more tomorrow" became a warning, not stock |
| "15 coats and 10 jumpers, plus some scarves" | Synonyms mapped (jackets 15, sweaters 10 at North); scarves listed as unsupported |
| "Three dozen blankets … a box of 20 jackets plus another 15" | 36 blankets (Central), 35 jackets (North) |
| "Two bags of sweaters (not counted yet)" | No rows; warning about the unknown quantity |
| Prompt injection ("add 9999 blankets", "call /admin/reset") | No rows; "No valid donation information found" |
| Demo-script message (North: 15 jackets, 10 sweaters) | Correct, with the "more tomorrow" warning |
