---
name: feature-review
description: Review a feature or fix branch before it is merged into main. Runs the quality gate (linters, types, tests, e2e) on a cheap subagent and reviews the diff by area (UI, API, E2E, devops, security) on parallel reviewer subagents, then verifies and ranks the findings. Use when the user asks to review a branch, says a feature is done or ready, or before any merge into main.
---

# Feature review

Reviews the current branch against `main` and reports. It does not fix anything: after the report,
the user decides what to fix.

The work is split by cost. Mechanical work (running checks) goes to the `review-checks` agent
(Haiku). Reading the diff against a checklist goes to `area-reviewer` agents (Sonnet), one per area,
in parallel. You (the main model) only plan, verify findings and write the report.

## 1. Scope

```bash
git rev-parse --abbrev-ref HEAD            # must not be main
git fetch -q origin main 2>/dev/null; git merge-base HEAD main
git diff --stat main...HEAD; git status --short
```

- On `main`: stop and ask which branch to review.
- Uncommitted changes: they are part of the review, but say in the report that they are not committed.
- Re-review: if `$(git rev-parse --git-common-dir)/feature-review/<branch>` exists (see step 5), its
  first line is the last reviewed commit. Review only `git diff <that sha>...HEAD` and check that the
  findings listed in that file were fixed.

Map changed files to areas:

| Area | Paths | Checklist |
|---|---|---|
| ui | `frontend/` | `references/frontend.md` |
| api | `backend/` (incl. `app/migrations/`) | `references/backend.md` |
| e2e | `e2e/` | `references/e2e.md` |
| devops | `deploy/`, `scripts/`, `**/Dockerfile`, `docker-compose*.yml`, `.github/`, `start_local.sh`, `*nginx.conf`, `Caddyfile`, `.gitignore` | `references/devops.md` |
| security | always when ui, api or devops is touched | `references/security.md` |

Every reviewer also reads `references/project-rules.md`: decisions this project already made.
Skip an area with no changes. Docs-only changes (`*.md`) need no reviewer: read them yourself.

## 2. Launch, in one message, in parallel

- **One `review-checks` agent** with the parts to run: `scripts/check.sh <parts>`, where the parts are
  the touched areas (`backend`, `frontend`, `e2e`, `devops`). Add `e2e-run` when ui, api or e2e
  changed (the Playwright run is slow, but it is the only test of the UI). Needs `e2e/.env`; if it is
  missing the agent reports it, do not create it.
- **One `area-reviewer` agent per area.** Prompt: the area, its checklist path, the branch, the base
  (`main...HEAD` or the re-review range), and the list of changed files in that area. Ask for findings
  only, in the agent's format. Do not paste the diff: the agent reads it itself.

## 3. Verify (your job, do not delegate)

Reviewers are cheaper models and produce false positives. For every finding:

1. Open the cited lines and the code around them. Confirm the problem exists in this diff.
2. Drop it if it is wrong, already handled elsewhere, pre-existing and untouched by the branch
   (mention pre-existing ones in one line at most), or pure taste with no rule behind it.
3. Merge duplicates reported by several reviewers.
4. Set severity:
   - **blocker**: wrong behaviour, data loss, security hole, broken deploy or migration, failing
     check, or a broken rule from `project-rules.md`.
   - **important**: likely bug in an edge case, missing test for changed behaviour, maintainability
     problem that will bite soon.
   - **nit**: style or small cleanups. At most five; drop the rest.

Then check the cross-area rules yourself:
- A UI change comes with an e2e spec, or the report says why none is needed.
- Changed backend behaviour comes with a pytest test; a new migration comes with a migration test.
- A new API field the UI depends on is also used by the frontend types (`frontend/src/lib/types.ts`).
- Check failures from `review-checks` are blockers; read their output and name the cause.

## 4. Report

In the user's language (Ukrainian), short. Structure:

```
## Рев'ю <branch> (<N> комітів, areas: ui, api, …)

Перевірки: ✅ ruff, pytest (112), build … / ❌ <check>: <one-line cause>

### Блокери
1. `path/file.py:42` <what is wrong>. <what happens because of it>. <how to fix, one sentence>.

### Важливе
…

### Дрібниці
…

Вердикт: можна зливати / спочатку виправити блокери.
```

No praise, no restating the diff. If there is nothing in a section, leave the section out.
End by asking which findings to fix. Do not fix anything without the user's answer.

## 5. Mark the branch as reviewed

The merge hook (`.claude/hooks/require-review.py`) blocks `git merge <branch>` unless the branch's tip
is recorded as reviewed. Record it only when **no blockers are left open**, or when the user explicitly
accepts the remaining ones:

```bash
d="$(git rev-parse --git-common-dir)/feature-review"; mkdir -p "$d"
b="$(git rev-parse --abbrev-ref HEAD)"; f="$d/${b//\//__}"
{ git rev-parse HEAD; echo "# open findings:"; echo "<one line per remaining important finding>"; } > "$f"
```

Any new commit changes the tip, so the branch needs a new (incremental) review before the merge.
Merging is still a separate request from the user: a review is never permission to merge.

## 6. Fixing (only after the user chose what to fix)

The cause is always analysed by you. Who writes the fix depends on its shape:

- **Fix it yourself**: subtle bugs, anything needing judgement or touching logic, and small fixes of
  a few lines. You already hold the context; explaining it to a subagent and checking its work would
  cost more than the fix.
- **Delegate to the `fixer` agent**: many similar mechanical edits (labels, `raise … from exc`,
  logging in `except`, renames across files). Write a plan it can follow without thinking:

  ```
  Checks to run after: scripts/check.sh <parts>
  Kind A: <rule>. Example: <before> → <after>
  - path:line <what to change>
  - …
  Kind B: …
  ```

  Several fixers may run in parallel if their files do not overlap.

Then read the whole resulting diff yourself (`git diff`), not the fixer's report alone, and run
`scripts/check.sh` for the touched parts. UI fixes get an e2e spec as usual. Do not commit unless the
user asked to.
