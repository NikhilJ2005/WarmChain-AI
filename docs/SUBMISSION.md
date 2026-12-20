# Submission write-up (draft: edit into your own words before submitting)

**Project:** WarmChain AI · **Brief:** Blanket Run · **Region:** ap-southeast-2
**Repo:** https://github.com/NikhilJ2005/WarmChain-AI · **Video:** _add link_ · **Live app:** _add Amplify URL_

## The problem
A volunteer group collecting winter blankets and jackets coordinates through chats and spreadsheets. Two
volunteers end up driving to collect the same bundle, the same stock gets promised to two shelters, and when a
shelter's needs change mid-route nobody knows where goods in a car should go. The brief calls this the hard part:
keeping stock accurate under concurrent claims and changing demand.

## What I built
WarmChain AI is one workflow from donation to delivery. The organizer records donations (typed, or drafted by
Claude on Amazon Bedrock from a pasted message), records shelter requests by priority, and sees a deterministic
allocation plan that states the shortage honestly (120 blankets vs 150 needed → 30 short). Approving a line
reserves stock and opens a delivery task. Volunteers claim, collect and deliver. A live dashboard, a "balances
reconcile" check and an audit log show that every blanket is counted exactly once.

## How it works on AWS
- **Amazon DynamoDB:** every change is a single `TransactWriteItems` with conditions. A claim only succeeds if the
  task is still OPEN at the expected version with no volunteer; an approval only succeeds if the lot still has
  enough stock; a receipt keyed by the client's idempotency key commits in the same transaction, so retries
  are never applied twice and the audit trail can't diverge from the data.
- **AWS Lambda + Amazon API Gateway (HTTP API):** a FastAPI backend (Python 3.13, arm64). Concurrent requests
  really do run in parallel, which is what makes the race tests meaningful.
- **Amazon Bedrock (Claude Haiku 5.5 or Amazon Nova Lite, chosen by a deploy parameter):** drafts donation rows from
  free text with a schema-constrained output. It is read-only by design: output is re-validated, uncertain fields
  are flagged for the organizer, failures fall back to manual entry, and it is called through an IAM role with no
  API keys. *Honest status:* on our new hackathon account Bedrock currently refuses every model ("Operation not
  allowed", consistent with pending account verification), so the live demo shows the safe fallback. The integration
  is covered by tests and works without code changes once access is granted.
- **AWS SAM:** one template defines the four tables (plus a GSI for the volunteer board), the function, the API
  and least-privilege IAM. **AWS Amplify Hosting** serves the Next.js frontend from `main`.

## Evidence (not claims)
- **40/40 simultaneous races passed against the deployed API and real DynamoDB:** 20 two-volunteer claim races
  (exactly one winner each time, stored owner = winner, winners split 9/11) and 20 two-approval races for the last
  unit (exactly one reservation, never negative); **0 invariant violations** afterwards. Raw results are in the repo.
- **98 automated tests** in CI (pytest + moto), including 300 randomized planner properties, invalid-input,
  idempotency, state-transition, AI-failure and prompt-injection cases.
- Every result, and what was only tested locally, is logged in `docs/EVIDENCE.md`.

## Trade-offs and limitations
- Demo personas instead of real authentication (production: Amazon Cognito).
- Bounded table scans for reads, fine for one organizer; production would add access-pattern indexes.
- The planner is a priority-based feasible allocator, not a global optimiser; no routing.
- **AI drafting is not live on our account:** Bedrock refuses every model ("Operation not allowed", consistent with
  pending account verification). The feature is built and tested and fails safe: nothing is written, and manual entry
  covers the whole workflow. It works without code changes once Bedrock access is granted.
- Receipts instead of DynamoDB client request tokens, chosen deliberately so that legitimate client retries are
  never rejected.
- Robustness evidence beyond unit tests: an 8,000-step chaos soak (0 server errors, 0 invariant violations) and
  browser tests with injected failures (API down, lost responses, retries). They found and fixed two real bugs
  before submission.

## AI tools used
Built with **Claude Code** as a coding assistant. I set the scope, made the design decisions (logged as D1–D20 in
`docs/PLAN.md`), deployed and verified everything on AWS, and reviewed and merged each milestone through pull
requests. Third-party libraries: FastAPI, Pydantic, Mangum, Boto3, the Anthropic Python SDK, Next.js, Tailwind CSS,
moto, pytest. All data shown is synthetic.
