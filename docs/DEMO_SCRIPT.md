# Demo video script (target 2:50, hard limit 3:00)

Judges score only what the video shows. One story, the brief's hard part on screen, proof at the end.

## Before recording (10 minutes)

1. **Reset the data:** Dashboard → *Demo controls…* → key → *Reset demo data* (or `scripts/reset_demo.py`).
   The workspace then has 120 blankets at Central vs 150 needed (Riverside 60 urgent, Old Town 40 high,
   Eastgate 50 normal), plus jackets and sweaters at North.
2. **Warm up the Lambda:** open the Dashboard once. The first call after idle takes ~1–2 s.
3. **Two browser windows side by side.** Left: Organizer until 1:25, then switch *Acting as* to **Volunteer 1**.
   Right: **Volunteer 2** on *Volunteer tasks*, opened before 1:25. Use a normal window and a private window so
   they keep separate personas.
4. Zoom the browser to ~110% so text is readable on video. Close other tabs and notifications.
5. **Retake = reset.** Every take starts from a fresh reset.

## Script

| Time | Screen | Do | Say (roughly) |
|---|---|---|---|
| **0:00–0:20** | Dashboard | Point at *Blankets: 120 available*, *▲ 30 short*, the balance badge | "One organizer, one winter night. Donations arrive, three shelters need blankets, volunteers deliver. With group chats, two volunteers grab the same bundle and stock gets promised twice. WarmChain makes that impossible, and proves it on AWS." |
| **0:20–0:50** | Donations | **With the Gemini fallback deployed:** paste the message → **Read with AI** → the draft shows *"Drafted by Gemini … (fallback: Bedrock unavailable)"* → **Confirm**. Say: "Bedrock is first in the chain; it's blocked on our new account, so the app fell back to a second provider automatically. Either way the AI only drafts; I confirm." **If AI works:** paste *"North received 15 jackets and 10 sweaters. More may come tomorrow."* → **Read with AI** → draft + warning → **Confirm**. **If not (current state):** paste it → **Read with AI** → show *AI unavailable, enter manually* → type 2 rows (North: 15 jackets, 10 sweaters) → **Confirm** | AI works: "Amazon Bedrock drafts the rows; 'may come tomorrow' became a warning, not stock. I review and confirm, and that confirm is one atomic DynamoDB transaction." AI blocked: "AI drafting runs on Amazon Bedrock. Our new account is still being verified, so Bedrock refuses, and you can see the app fails safe: nothing is saved, manual entry works. Two rows, one atomic DynamoDB transaction." |
| **0:50–1:25** | Requests & planner | Show *120 available · 150 still needed · 30 short* → **Approve** the Riverside (urgent) line, then the Old Town line → two OPEN tasks appear | "The planner serves urgent first, then the oldest, and shows the shortage honestly: 30 blankets short. Approving reserves stock and opens a delivery task, in one transaction with a receipt." |
| **1:25–2:05** | **Split screen: Volunteer tasks** in both windows (Volunteer 1 left, Volunteer 2 right) | Both see the Riverside pickup → click **Claim** left, then right → right shows *"Already taken … by v1"* → left: **Mark collected**, **Mark delivered** | "The hard part: two volunteers, one bundle. A DynamoDB conditional write lets exactly one claim win. The other is told immediately. Delivery then moves reserved to delivered on the lot and the request together." |
| **2:05–2:35** | Volunteer tasks → **Race test** on the Old Town task (5 at once) → **Audit** → click the Riverside task ID | Show *"✓ Exactly one winner; 4 rejected"* → show the task's history *Approved → Claimed → Collected → Delivered* | "Not one race, five at once: still exactly one winner. And every change has a receipt written in the same transaction, so the audit trail can't miss or invent anything. If demand changes after planning, stale approvals are rejected, and goods in a car can be redirected." |
| **2:35–2:50** | README "Proof on real AWS" table, or `docs/EVIDENCE.md`, then the Dashboard badge | Point at 20/20, 20/20, 0 violations | "We ran 40 simultaneous races against the deployed API and real DynamoDB: 40 out of 40 correct, zero balance errors. Infrastructure is one SAM template, with 98 automated tests. WarmChain: every blanket counted once." |

## If something goes wrong while recording

- **AI box says unavailable** (expected while the account is restricted): use the AI-blocked line above. It's honest,
  and it shows a real engineering property: the AI can't break or block the workflow. Test the AI once right before
  recording: if verification has finished, it may just work.
- **A click shows a 409 you didn't plan:** it is the system working. Explain it in one sentence, or reset and retake.
- **Over time:** cut the Audit click first (2:20–2:35), never the split-screen claim.
- **Practise the split-screen once** before recording: click Claim in the left window, then immediately in the right.

## Upload checklist

- Under 3:00, 1080p, audio clear, no account IDs or keys on screen (the demo key field is a password box).
- YouTube **Public or Unlisted**; open the link in a signed-out browser before submitting.
