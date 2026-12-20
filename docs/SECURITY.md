# Security notes

## Design
- **No long-lived AWS secrets.** The Lambda reaches DynamoDB and Bedrock through a least-privilege IAM role with
  temporary credentials; the repo and the website build contain no keys. The one external secret, the optional
  Gemini fallback key, is a NoEcho stack parameter, sent only in an HTTPS header (never in a URL), and never
  returned by the API (tested). Production would move it to AWS Secrets Manager. The demo reset key is a NoEcho stack
  parameter and is never committed or built into the frontend.
- **Every write is validated and conditional.** Pydantic schemas (closed vocabularies, strict integers, no extra
  fields), then DynamoDB condition expressions inside one transaction. A failure writes nothing.
- **AI output is untrusted.** The parse endpoint cannot write; the model's answer is re-validated; the donation
  message is wrapped as data. Prompt injection was tested and produced no writes.
- **Errors never leak internals.** One envelope; transient AWS failures are 503; unexpected errors are 500
  `INTERNAL_ERROR`, with the trace in CloudWatch Logs only.
- **Out of scope (documented):** real authentication (personas are demo-only; production would use Amazon
  Cognito) and rate limiting (production would add AWS WAF or API Gateway throttling).

## Dependency audit (2026-12-19)
- **Python runtime:** `pip-audit -r backend/requirements.txt` reports **no known vulnerabilities** after upgrading to
  FastAPI 0.168.3 / Starlette 1.11.2 / Mangum 0.22.0 / Pydantic 2.14.4 (all 116 tests pass on the new stack).
- **Frontend:** `npm audit --omit=dev` reports PostCSS advisories through Next.js 15 (fix requires the Next 16
  major). **Not exploitable here:** PostCSS runs only at build time on the project's own CSS, and the site is a
  static export with no Next.js server at runtime. Planned: upgrade to Next 16 after the hackathon.
- **Secret scan** of the full git history (AWS key patterns, the demo key, the account ID): no findings.
