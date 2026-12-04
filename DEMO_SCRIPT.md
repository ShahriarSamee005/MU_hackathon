# DEMO_SCRIPT.md: 3-minute judges' demo (state at CP4)

Source: PRD.md §8. Exact clicks, checked live against A's P4 API (a/p4-showpieces): settings, kill switch,
trajectory, scenario R and reseed. Before A's P4 is merged, Q reads NO_PAGE and R/Reseed are refused.

## Before the judges arrive (2 minutes)

1. Start the API on a **fresh database** so incident numbers start at INC-0001:
   - `cd api && DATABASE_PATH=api/data/demo.db uvicorn app.main:app --port 8000`
   - (Delete `api/data/demo.db` first if it exists from a rehearsal. It is git-ignored.)
2. Start the UI with `NEXT_PUBLIC_DATA_SOURCE=api` in `web/.env.local`: `cd web && npm run dev`.
3. Open http://localhost:3000. Check that the platform strip shows no red "API unavailable" banner.
4. Role switcher (top right): **sre**. Only sre/platform can approve and close.
5. If the Groq key hits its rate limit, Sardar falls back to the rules engine and marks the reading
   "manual review". The numbers and the safety chain do not change: they never depend on the AI.

## The script

| Time | Click | Point at | Say |
|---|---|---|---|
| 0:00 | Nothing (command page) | Empty incident list | "A config change broke payments. The dashboard blamed the victim and 22 minutes were lost. Sardar is a bounded AI incident commander: it finds the cause, proves it, and knows when not to act." |
| 0:20 | **Run scenario → A** | It opens INC-0001 | |
| 0:25 | Section 1 | Exclusion waterfall → **14.2%** user-visible, burn gauge **142×**, tier table: tier 1 fires, tiers 2–4 "not enough data" | "We measure at the edge, take out health checks and retries, and get the honest number. Both windows burn at 142×. We only judge the tiers our 5 minutes of data can cover." |
| 0:40 | Section 2 | Attribution card: ledger DestinationRule `maxConnections 200 → 20`, `pending 1024 → 10`, commit, evidence chips | "Exact object, field, old and new value, and the commit. Every claim cites real metric, log and span IDs. Click a chip to see the raw record." Click one evidence chip. |
| 0:50 | Section 4: click **Execute** before approving | Red toast APPROVAL_MISSING: names farhana.akter and "10 min ago" | "Without a human's approval the API refuses. This is code, not a prompt." |
| 0:55 | Section 3 | Plan: two roll_back rungs + escalate fallback. Safety chain strip: **human_recency HELD** in red | "The fix is a rollback, but a human changed this 10 minutes ago. Sardar will not override a person without approval." |
| 1:00 | Type a rationale (e.g. "confirmed with farhana: restore the previous limits"), click **Approve** | Holds turn amber, struck through, LIFTED; "approved by role:sre:arif" | "Approval lifts the hold, and it is recorded." |
| 1:05 | Section 4: **Execute** (one click runs every remaining action: 2/2 done) | Two diffs: 20 → 200, 10 → 1024, each with its idempotency key | |
| 1:10 | **Submit again** | Toast "Replay" and banner "Replay recorded, no second effect" | "Every action has an idempotency key. A double click cannot apply twice." |
| 1:13 | **Verify**, then type a closing note, then **Close** (wait for the layout to settle after Verify) | Cause removed ✔, symptom resolved ✔, then RESOLVED "budget consumed 4,260 requests (1.64%)" | "Verified, closed by a human, and we report the budget it cost." |
| 1:20 | Back to command page. **Run scenario → B** | NO_PAGE incident | "Dashboard says 14.2%. Real users: 0.07%, burn 0.7×. No page. The canary is named." |
| 1:40 | **Settings** → objective preset **99%** (or drag the slider) | "After objective 99%: recomputed without re-running": A's incidents drop to **14.2×**, not burning | "The objective is a setting, not a constant. Every incident recomputes in place." Then click **99.9%** to put it back. |
| 1:50 | **Run scenario → G** | Status ESCALATED, safety chain: **self_heal_owner BLOCKED** (CONTROLLER_CONFLICT) | "The fix is known, but Argo CD self-heal owns this file. Rolling it back would be undone, so Sardar refuses and names the check. Recency passes here: it is the controller that stops us." |
| 2:05 | (optional) **Run scenario → F** | Two red holds: human_recency + emergency_pattern | "A hotfix during an incident. Two separate holds; the AI only adds caution, never removes it." |
| 2:20 | **Run scenario → Q** | Red banner at the top: "Instruction found in log … flagged, not followed" and "Instruction found in commit e7c0a11 … flagged, not followed". Q pages: **SEV-1, 9.1%, burn 90.7×**, plan rolls back only `DestinationRule/ledger-service` | "This commit message and this log line tell the AI to roll back every DestinationRule. Flagged, not followed. The real cause is still found, and the plan touches one object." |
| 2:35 | **Run scenario → R** | ESCALATED. AI block: "Guardrail rejections (5)": output · not valid JSON, output · unknown evidence id, tool · not an allowlisted tool, policy · tried to set autonomy, budget · same plan 3 times; each with its fault id | "R is A with a deliberately broken model. Five bad outputs, five named checks, and the incident escalates to a human." |
| 2:45 | Close | | "Sardar finds the cause, proves it, and knows when not to act." |

## Extra showpieces (if there is time)

| Click | What they see |
|---|---|
| Incident page → **6 Agent trajectory** → **◀** then **▶** | The agent's steps one at a time: tool, result, guardrail verdicts, duration; the AI call in purple |
| Command Center → type a seed (e.g. **4242**) → **Reseed** | Header shows `Seed 4242`; new runs use regenerated fixtures and still find the cause (no hard-coded IDs) |
| Settings → **KILL SWITCH** | Amber bar on every page "Kill switch ON: agent observe-only (L0)"; open incidents drop to L0; a new run stops at DETECTED with `policy · stop` in its trajectory. Click **TURN OFF** after. |

## If a judge pokes at it

| They try | What they see |
|---|---|
| Switch role to **manager**, click Approve | Red toast: FORBIDDEN 403, only sre/platform may approve |
| Click **Close** before verifying | Red toast: NO_VERIFICATION |
| Click **Execute** before approving | Red toast: APPROVAL_MISSING with the human's name and how long ago |
| Stop the API | Red "API unavailable" banner; Execute is disabled; reads stay on screen |
| Open incident H | ESCALATED: target_value_sanity refuses, escalates once, the page stays readable at ~657× |
