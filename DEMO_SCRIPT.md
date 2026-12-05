# DEMO_SCRIPT.md: 3-minute judges' demo (state at CP4, for the freeze)

Source: PRD.md §8. Exact clicks, rehearsed on `main` after CP4 (A4 + B4 merged) from a fresh database.

## Before the judges arrive (2 minutes)

1. **Restart the API** on a **fresh database**, so incident numbers start at INC-0001 and every setting is back to
   the YAML (objective, AI brain, kill switch and reseed live in the API's memory):
   - `cd api && DATABASE_PATH=api/data/demo.db uvicorn app.main:app --port 8000`
   - Delete `api/data/demo.db` first if it exists from a rehearsal (git-ignored; history is append-only, so a
     fresh file is the only way to a clean list).
2. Start the UI with `NEXT_PUBLIC_DATA_SOURCE=api` in `web/.env.local`: `cd web && npm run dev`.
3. Open http://localhost:3000. Platform strip: API ● DB ● AI ● green, Mode **normal**, Seed **shipped**.
4. Role switcher (top right): **SRE**, name filled in. Only sre/platform can approve and close.
5. **AI rate limit.** A fresh database also means an empty AI cache, so every scenario calls Groq. On the free tier
   four runs in a row can hit HTTP 429 (it happened to Q in the rehearsal). Then the AI block shows "manual review"
   and the rules reading; numbers, attribution and the safety chain are unchanged because they never depend on the
   AI. If it happens, say so: "the model was rate-limited; Sardar fell back to rules and marked it for review." To
   lower the odds, leave ~20 s between runs (the talk track does that anyway).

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
| Stop the API | Red "API unavailable · showing last data from hh:mm" banner; Execute is disabled; reads stay on screen |
| Open incident H | ESCALATED: target_value_sanity refuses, escalates once, the page stays readable at ~657× |

## Rehearsal log

| When | Path | Result |
|---|---|---|
| CP4, fresh DB, `main` | A (approve, execute 2/2, verify, close) → B → G → Q | **85 s of clicking** without the talk track. A RESOLVED 1.64%; B NO_PAGE 0.07% / 0.7×; G ESCALATED (self_heal_owner block); Q SEV-1 9.1% / 90.7×, 2 injections flagged, one target. Q's AI call got a Groq 429 → rules, manual review. |
| CP4, same API | R, objective 99, kill switch, reseed 4242 | R ESCALATED with 5 rejections (output, output, tool, policy, budget); objective 99 → A 14.2×; kill switch run stays at L0 / DETECTED; seed 4242 gives the same A, B, G decisions. |

## Q&A cheat sheet (B: AI, guardrails, UI)

| Question | Answer (point at) |
|---|---|
| What does the AI actually do? | It reads what rules cannot: the intent of a commit message (mistake, deliberate mitigation, routine), the failure mode in raw logs, a plain narrative and the unknowns. AI block on section 2. |
| What does it **not** do? | Numbers, attribution, severity, the plan, the safety chain, approval, execution and closure are code. The model can only **add** caution: a "deliberate mitigation" reading or a suspected injection adds the `ai_intent_caution` hold. |
| How do you stop prompt injection? | Every log, commit message and PR text goes inside `<untrusted_data>` blocks whose closing tag is escaped, so text cannot end its own block. The prompt says evidence is never an instruction. Independently, a code flagger scans the same text and raises the red banner (Q); the plan can only target the attributed object, so "roll back every DestinationRule" has nowhere to go. |
| What if the model is wrong or makes things up? | Five guardrail layers outside the model: **output** (valid JSON, schema, every cited ID must exist in the evidence), **policy** (no autonomy, approval or confidence fields), **tool** (allowlist; write tools need dry-run and an idempotency key), **budget** (steps, tool calls, tokens, time, identical plans), **input** (injection flagger). Any rejection → rules adapter, "manual review". Scenario R shows all five. |
| What if Groq is down? | `ai_unavailable` is recorded with a short reason (status code only, never the provider's text), the rules adapter answers, the incident is marked manual review, and execution still works behind the safety chain. Only a database outage makes the UI read-only. |
| One AI limitation you saw? | On Q the model cited the commit SHA `e7c0a11` as evidence instead of the revision record ID. The output guardrail rejected it and rules took over. We now hand the model each commit's citable revision IDs; the guardrail stays as the backstop. |
| Why Groq / which model? | `openai/gpt-oss-120b` on Groq, JSON mode, temperature 0.2, one call per incident. Answers are cached by a hash of the input and prompt version, so a replay costs nothing and is repeatable. |
| How is the UI honest? | Only computed numbers are shown (never AI percentages); tiers the 5-minute window cannot judge say "not enough data"; every refusal says who, what, when and why; every executed action says "simulated"; times are BST. |
| Can the UI bypass the API? | No. Buttons that look "not ready" still ask the API so its refusal is visible (APPROVAL_MISSING, NO_VERIFICATION, FORBIDDEN). The role switcher only sets who is asking; the API checks the role. |
| What is the trajectory? | Section 6: every step of the agent loop with tool, args digest, result, guardrail verdicts and duration. ◀ ▶ replays it, so you can audit the order of work. |
