# PLAN: shared overview

> Two builders, about 10 hours. **Person A** = backend core + integrator (owns `main`).
> **Person B** = AI + guardrails + UI.
> Detailed task lists and Claude Code prompts: **PLAN_PERSON_A.md** and **PLAN_PERSON_B.md**.
> Progress: **TRACKER.md**. Rules: **RULES.md**.

Clock times assume a start at **22:45 BST**. If the official code freeze is earlier, shift everything earlier and cut Phase 4 first.

---

## 1. Phases at a glance

| Phase | Time (BST) | Person A | Person B | Checkpoint |
|---|---|---|---|---|
| **P0** Setup | 22:45–23:15 | Repo, docs, scaffold, fixtures, architecture test | Next.js + Tailwind + tokens, Groq key test | **CP0** 23:15 |
| **P1** Observe | 23:15–01:15 | SLI, exclusions, budget, burn, tiers, recompute + sample JSON | UI shell on mock JSON (Command Center + Incident page sections 1–2) | **CP1** 01:15 |
| **P2** Attribute + AI | 01:15–03:45 | Mechanisms, attribution, severity, blast radius | Reasoning adapters (groq, rules, fault) + all guardrails | **CP2** 03:45 |
| **P3** Decide → Close | 03:45–06:15 | Lifecycle, ladder, safety chain, execute, verify, API, agent loop (plugs in B's guardrails) | Wire UI to the real API: sections 3–5, actions, toasts | **CP3** 06:15 |
| **P4** Showpieces | 06:15–07:45 | Scenario Q adapter, reseed, restart test, README | Settings page, trajectory view, kill switch, AI brain switch, polish | **CP4** 07:45 |
| **P5** Freeze | 07:45–08:35 | Final merge, tag, commit hash, **submission form** | Rehearse the 3-minute demo, record a backup video (optional) | **FINAL** |

**Cut order if late:** P4 Settings polish → Q adapter → trajectory view → docker-compose. **Never cut:** CP3 gates.

---

## 2. Git workflow (who pushes what, how)

### 2.1 Setup (P0, Person A)
```bash
# Person A
git init sardar && cd sardar
# FIRST 5 MINUTES: push docs only, so B can clone immediately
# add docs/, AGENTS.md, .gitignore, .env.example
git add -A && git commit -m "[P0][A] docs and project rules"
git branch -M main
git remote add origin https://github.com/<team>/sardar.git
git push -u origin main
# GitHub → Settings → Collaborators → add Person B

# then on branch a/p0-scaffold: fixtures/, tools/make_fixtures.py, api/ scaffold, CLAUDE.md
# (B builds web/ on branch b/p0-web at the same time; web/ is B's folder)
# at CP0 A merges both branches into main (same steps as §2.3), then:
git tag cp-0 && git push origin main cp-0
```
```bash
# Person B (after CP0)
git clone https://github.com/<team>/sardar.git && cd sardar
```

`.gitignore` must contain: `.env`, `api/data/*.db`, `api/.venv/`, `web/node_modules/`, `web/.next/`, `__pycache__/`, `fixtures-seed-*/`.

### 2.2 Every phase
```bash
# Both, at phase start
git checkout main && git pull
git checkout -b a/p1-observe          # Person A  (pattern: a/p<N>-<topic>)
git checkout -b b/p1-ui-shell         # Person B  (pattern: b/p<N>-<topic>)

# During the phase: commit after every passing test or every 30–45 min
git add -A
git commit -m "[P1][A] observe: exclusion waterfall + per-rule counts"
git push -u origin a/p1-observe       # push often: it's your backup
```

**Commit message format:** `[P<phase>][A|B] <area>: <what changed>`. Examples:
`[P2][B] guardrails: output layer rejects unknown evidence IDs` · `[P3][A] safety: self_heal_owner guard + test G`.

### 2.3 At every checkpoint (15 minutes before the phase ends)
1. **Both:** stop new features. Run your own checks (see your plan). Commit and push your branch.
2. **Person B:** message A: "b/p1-ui-shell pushed, checks pass."
3. **Person A (integrator) merges:**
   ```bash
   git checkout main && git pull
   git merge --no-ff a/p1-observe -m "Merge P1 A: observe"
   git fetch origin && git merge --no-ff origin/b/p1-ui-shell -m "Merge P1 B: ui shell"
   (cd api && pytest -q) && (cd web && npm run build)
   ```
4. **Both:** run the **checkpoint checklist** in TRACKER.md together on `main`. Tick it.
5. **Person A:** `git push origin main && git tag cp-1 && git push origin cp-1`
6. **Both:** `git checkout main && git pull`, then start the next phase branch.

**Only Person A pushes to `main`.** Exception: if A is stuck for more than 15 minutes, B may merge using the same steps and tell A.

### 2.4 Conflicts and contract changes
- **File ownership prevents most conflicts** (RULES.md §4). Don't edit files you don't own.
- **Contract change** (SCHEMA.md, `domain/models.py`, `config/*.yaml`): agree in chat, then **Person A** commits it on `main` as `[CONTRACT] <change>`, pushes, and B pulls and rebases: `git pull --rebase origin main`.
- **Merge conflict:** SCHEMA.md is the source of truth. Resolve together, never alone.

### 2.5 Final freeze (P5)
```bash
# Person A
git checkout main && git pull && (cd api && pytest -q) && (cd web && npm run build)
git tag final && git push origin main --tags
git rev-parse final       # → give this hash to the judges. README says "Frozen commit: the commit tagged final"
```
**Team leader:** fill the **Team Submission Form** (link in the leader's email) with the repo URL and the frozen hash. **The form closes 24 hours after the official start.**
**After the freeze: no code, prompt or config changes.** Running the app and entering demo data is allowed.

---

## 3. Checkpoint rules

- Each checkpoint has a **fixed checklist** (TRACKER.md). Both people tick it on `main`, not on branches.
- **Pass:** tag `cp-N`, move on.
- **Fail:** **20-minute fix window.** Still failing → cut or simplify the feature, mark it `CUT → proposed` in TRACKER.md, tag anyway, move on. Never lose a whole phase to one bug.
- At each checkpoint, also do a **2-minute demo dry-run** of whatever works so far. It catches UI-API mismatches early.

---

## 4. Integration points (where A and B depend on each other)

| When | A gives B | B gives A |
|---|---|---|
| CP1 | `api/samples/incident_A.json`, `incident_B.json` (real ObserveResult inside an IncidentDetail shape) | Feedback on any field the UI needs that's missing → contract change |
| CP2 | Real `Attribution` for A, E, F, G, H in `api/samples/` | `Reasoning` adapters + `guardrails.py` with the functions in TECHSPEC §13, tested |
| CP3 | Running API on :8000 with all endpoints | UI calling every endpoint; list of API bugs found |
| CP4 | Q runnable, reseed endpoint | Settings and trajectory using real endpoints |

---

## 5. Definition of done (for the whole build)

- [ ] A, B, G, Q demo path works from a **fresh database** in under 3 minutes
- [ ] All tests green: `cd api && pytest -q`
- [ ] README: setup, config, run commands, roles, reseed, AI approach, one AI limitation, what is simulated, what is proposed (with one line each), the frozen commit hash
- [ ] No secrets in git (`git log -p | grep -i "gsk_"` returns nothing)
- [ ] Both people can explain every part (swap and explain each other's part once at CP4)
