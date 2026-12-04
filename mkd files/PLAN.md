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

### 2.3 At every checkpoint (15 minutes before the phase ends): pull requests

Both people's work reaches `main` **only through a pull request (PR)**. This gives a clean, reviewable history that judges can read.

1. **Both:** stop new features. Pull the latest `main` into your branch (§2.6, step 3), run your own checks, push.
2. **Both:** open a PR from your branch into `main`:
   ```bash
   gh pr create --base main --head b/p1-ui-shell \
     --title "[P1][B] UI shell on mock data" \
     --body "Checks: npm run build ✔, A/B mocks render ✔. Notes: <anything A must know>"
   ```
   (No `gh`? Use GitHub → "Compare & pull request".)
3. **Person A (integrator)** reviews both PRs for 2–3 minutes: right files only (RULES.md §4), no `.env`, no hard-coded IDs. Then merges **A's PR first, then B's**:
   ```bash
   gh pr merge <A-pr-number> --merge --delete-branch
   gh pr merge <B-pr-number> --merge --delete-branch
   ```
   If B's PR conflicts after A's merge: **B** resolves it on B's branch (§2.6, step 3), pushes, and A merges.
4. **Both:** pull `main` and run the **checkpoint checklist** in TRACKER.md on `main`:
   ```bash
   git checkout main && git pull origin main
   (cd api && pytest -q) && (cd web && npm run build)
   ```
5. **Checklist fails?** Fix on a `fix/cp<N>-<topic>` branch, then PR and merge. You get 20 minutes, then cut (§3).
6. **Person A tags:** `git tag cp-1 && git push origin cp-1`
7. **Both:** start the next phase branch from the fresh `main` (§2.2).

**Only Person A merges PRs into `main`.** Exception: if A is stuck for more than 15 minutes, B may merge and tell A. **Nobody pushes directly to `main`**, except the P0 docs push and `[CONTRACT]` / `[SAMPLES]` commits (§2.4).

### 2.4 Conflicts and contract changes
- **File ownership prevents most conflicts** (RULES.md §4). Don't edit files you don't own.
- **Contract change** (SCHEMA.md, `domain/models.py`, `config/*.yaml`): agree in chat, then **Person A** commits it directly on `main` as `[CONTRACT] <change>` and pushes. Both pull it into their branch right away (§2.6, step 2).
- **Samples for B mid-phase** (`api/samples/*.json`): **Person A** commits them directly on `main` as `[SAMPLES] <what>` and pushes. B pulls them the same way, so B never needs A's unfinished branch.
- **Merge conflict:** SCHEMA.md is the source of truth. Resolve together, never alone.

### 2.5 Messages (so nobody pulls at the wrong time)

| Who | When | Message (team chat) | Other person does |
|---|---|---|---|
| A | After a `[CONTRACT]` push | "pushed [CONTRACT]: <what changed>" | Pull now (§2.6, step 2) |
| A | After a `[SAMPLES]` push | "pushed [SAMPLES]: <files>" | Pull now, switch mocks to samples |
| Both | PR opened | "PR #<n> open, checks ✔" | A reviews |
| A | PRs merged | "main updated, cp-N checklist now" | Pull `main`, run the checklist together |
| A | Tag pushed | "cp-N tagged, start P<N+1>" | Branch from fresh `main` |
| Anyone | Stuck 20 min | "stuck on <x>, need 5 min" | Help, or agree to cut |

### 2.6 Pull system: when and how to pull

**Golden rules**
- On **your own branch**, always pull with **rebase**: `git pull --rebase origin main`. This keeps history straight.
- **Commit or stash first.** Never pull with uncommitted work.
- **Never rebase or force-push `main`.** After rebasing your own already-pushed branch, push with `git push --force-with-lease` (your branch only).
- Never commit the other person's files that you pulled in.

**1. At phase start (both)**
```bash
git checkout main && git pull origin main
git checkout -b a/p2-attribution        # or b/p2-ai-guardrails
```

**2. When the other person says "pushed [CONTRACT]" or "pushed [SAMPLES]" (both, right away)**
```bash
git add -A && git commit -m "[P2][B] wip: <what>"    # or: git stash
git pull --rebase origin main
git push --force-with-lease                           # only if your branch was already pushed
# if you stashed: git stash pop
```

**3. Before opening your checkpoint PR (both)**
```bash
git fetch origin
git log --oneline HEAD..origin/main     # shows what main has that you don't
git pull --rebase origin main           # bring it in, resolve conflicts, rerun your checks
git push --force-with-lease
```

**4. Every hour: check whether `main` moved (both, 10 seconds)**
```bash
git fetch origin && git log --oneline HEAD..origin/main
```
Empty output: nothing to do. Otherwise: do step 2.

**5. To try the other person's unfinished work without merging (optional)**
```bash
git fetch origin
git switch -c try/integration origin/main
git merge --no-edit origin/a/p3-decide-api origin/b/p3-ui-wiring
# test it, then throw it away:
git switch - && git branch -D try/integration
```

**6. After every pull, check what changed and react**

| Changed file | Do this |
|---|---|
| `api/requirements.txt` | `cd api && pip install -r requirements.txt` |
| `web/package.json` | `cd web && npm install` |
| `api/config/*.yaml` | Restart the API |
| `docs/SCHEMA.md` / `domain/models.py` | Re-read the change; update your code to match |
| DB tables in SCHEMA §3 | Dev only: delete `api/data/sardar.db`, restart |

Quick check: `git diff --stat ORIG_HEAD HEAD` after a pull lists the changed files.

**7. If a pull hits a conflict**
- `git status` shows the conflicted files.
- **During a rebase, "ours" and "theirs" are swapped.** Don't use `--ours` / `--theirs` blindly. Open the file and edit by hand.
- Your file: keep your version and add the incoming contract change. Their file: take their version exactly.
- `git add <file> && git rebase --continue`
- Confused? `git rebase --abort` puts you back where you were. Then call your teammate.

### 2.7 Final freeze (P5)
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
