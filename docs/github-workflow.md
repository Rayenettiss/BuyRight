# BuyRight: GitHub Workflow and Commit Conventions

## Overview

Every change reaches `main` through `dev`: one issue, one short-lived branch, one reviewed pull request, and a release PR at the end of each sprint.

1. Pick an issue (for example `#12`) from the sprint board.
2. Branch from `dev`: `feature/BR-12-short-slug`.
3. Commit in small steps using Conventional Commits.
4. Open a PR into `dev`. The CI jobs `backend` and `frontend` must pass and a teammate reviews it.
5. Squash and merge into `dev`, then delete the branch.
6. At the end of the sprint, open a release PR `dev` to `main` and merge it with a merge commit. A merge into `main` deploys to production.

`main` is always deployable. `dev` is the integration branch and the default branch of the repository.

## Branches

Only two branches live permanently, `main` and `dev`; everything else is a short branch that is deleted after merge.

| Branch | Purpose | Who merges into it | Lifetime |
| --- | --- | --- | --- |
| `main` | Production, always deployable. Merging deploys it. | Release PR from `dev` only | Permanent |
| `dev` | Integration branch and repository default | Feature, fix and chore PRs | Permanent |
| `feature/BR-<issue>-<slug>` | One feature or story | Its author, through a PR into `dev` | Deleted after merge |
| `fix/BR-<issue>-<slug>` | A bug fix | Its author, through a PR into `dev` (urgent production fixes: see Releases and hotfixes) | Deleted after merge |
| `chore/BR-<issue>-<slug>` | Config, dependencies, CI, docs | Its author, through a PR into `dev` | Deleted after merge |

Branch names use the GitHub issue number: `feature/BR-12-onboarding-wizard`, `fix/BR-27-verdict-score-rounding`, `chore/BR-2-ci-dev-trigger`. Lowercase, hyphens, no spaces. Every branch traces back to an issue.

Two GitHub rulesets enforce this. Nobody pushes directly to `main` or `dev`: both require a pull request and passing checks, and both block force pushes and deletion.

## Commit messages

Every commit follows Conventional Commits, so the history reads clearly and releases can be summarised from it.

```text
<type>(<scope>): <short summary>

[optional body: what and why, not how]

[optional footer: Refs #42 / Fixes #58]
```

**Types**

| Type | Use it for |
| --- | --- |
| `feat` | A new feature or user-visible behaviour |
| `fix` | A bug fix |
| `refactor` | Code change that neither fixes a bug nor adds a feature |
| `docs` | Documentation only |
| `style` | Formatting only, no logic change |
| `test` | Adding or fixing tests |
| `chore` | Config, dependencies, tooling, CI |
| `perf` | Performance improvement |

**Scopes** (the area touched): `scan`, `verdict`, `wallet`, `auth`, `search`, `wishlist`, `tick`, `db`, `ci`, `ui`. Omit the scope only when a change spans the whole project.

**Rules**

- Subject under 72 characters, imperative mood ("add", not "added" or "adds"), lowercase after the colon, no trailing period.
- One logical change per commit. If the summary needs "and", consider two commits.
- Use the body to explain why when the reason is not obvious.
- Link the issue in the footer: `Refs #42` while work continues, `Fixes #58` or `Closes #58` when the commit completes it.
- A breaking change adds `!` after the scope (`feat(api)!: rename wallet fields`) and a `BREAKING CHANGE:` footer.
- Never commit secrets, `.env` files, or generated folders (`node_modules`, `.venv`, `.next`).

**Good**

```text
feat(wallet): add monthly summary calculation
fix(verdict): round score to nearest integer
chore(ci): run CI on pushes to dev
docs: add GitHub workflow guide
test(verdict): cover negative available amount
```

**Bad**

```text
update stuff
fixed bug
WIP
feat: Added the wallet page and fixed login and updated deps.
```

The PR title follows the same format, because the squash merge turns it into the single commit on `dev`.

## Issues, labels and sprints

All work is tracked as GitHub Issues, grouped into sprints with milestones and followed on a Project board.

**Issues**

- One issue per task or story, with a clear title, a short description and acceptance criteria as a `- [ ]` checklist.
- The issue number becomes the branch name (`BR-12`) and is closed by the PR with `Closes #12`.
- Every issue has one assignee before the sprint starts.

**Labels**

| Group | Labels |
| --- | --- |
| Area (same as commit scopes) | `scan`, `verdict`, `wallet`, `auth`, `search`, `wishlist`, `ui`, `db`, `ci` |
| Type | `feature`, `bug`, `chore` |

**Sprints**

- One milestone per sprint (for example "Sprint 1") with a due date. Attach every sprint issue to it.
- A Project board with the columns Backlog, Sprint, In progress, In review, Done. Move a card to In progress when you create the branch and to In review when you open the PR; merging the PR closes the issue and moves it to Done.
- Anything found while working that is not part of the current issue becomes a new issue in the Backlog, not extra changes in the PR.

## Pull requests

A PR is one feature or fix, small enough to review in one sitting, and it always targets `dev` (except release and hotfix PRs).

**Opening a PR**

- Title in Conventional Commits form, for example `feat(wallet): add monthly summary calculation`.
- Fill the template: what, why, how to test, screenshots for UI changes, checklist.
- Write `Closes #<issue>` in the description.
- Keep it to one concern. Large changes are split into several PRs.

**Review**

- At least one teammate approves before merging. Nobody merges their own PR unreviewed. While the team is still being added the required approvals are set to 0 in the ruleset; raise it to 1 as soon as there is a second collaborator.
- Reviewers check the acceptance criteria, naming, tests, error handling, and that no secrets or hardcoded URLs were added. Comments are specific and kind.
- Aim to review within one working day, because a waiting PR blocks the next task.
- Fix review comments with new commits on the same branch; do not open a new PR.

**Merging**

| Target | Merge method | Why |
| --- | --- | --- |
| Feature, fix and chore PRs into `dev` | Squash and merge | One clean commit per change |
| Release PR `dev` to `main` | Merge commit | Keeps `dev` and `main` in sync; a squash would make `dev` look permanently ahead |

CI must be green and the branch must have no conflicts. After merging, delete the branch.

## Daily developer workflow

Every task follows the same loop, from a fresh `dev` to a merged PR.

**1. Start from an up-to-date dev**

```powershell
git checkout dev
git pull
git checkout -b feature/BR-12-onboarding-wizard
```

**2. Work and commit in small steps**

```powershell
git add .
git status
git commit -m "feat(wallet): add monthly summary calculation"
```

Read `git status` before every commit: no `.env`, no `.venv`, no `node_modules`.

**3. Run the checks locally before pushing**

```powershell
# backend (venv active)
cd backend
ruff check .
pytest

# frontend
cd ..\frontend
npm run lint
npm run build
```

**4. Push and open the PR into dev**

```powershell
git push -u origin feature/BR-12-onboarding-wizard
```

Open the PR on GitHub (base `dev`), fill the template, and ask a teammate for a review.

**5. After the merge, clean up**

```powershell
git checkout dev
git pull
git branch -d feature/BR-12-onboarding-wizard
```

If Git says the branch is not fully merged, that is normal after a squash merge; use `git branch -D` once you have confirmed the PR is merged.

**Staying in sync.** When `dev` moves while you work, bring it into your branch before merging:

```powershell
git fetch origin
git merge origin/dev
```

If there are conflicts, open the marked files, keep the right lines, then `git add` the files and `git commit`. Ask the author of the other change when you are unsure which side to keep. Merging `dev` into your branch often keeps conflicts small.

Push at the end of every work session so nothing lives only on one laptop.

## Releases and hotfixes

Code reaches production only through a release PR from `dev` to `main`, except for urgent hotfixes.

**Release (end of each sprint)**

1. Check that `dev` is green and the sprint's issues are merged.
2. Open a PR with base `main` and compare `dev`, titled `release: sprint N`, listing the merged changes.
3. Test the main user flows on the PR using the demo checklist (log in, onboarding, scan, product verdicts).
4. Merge with **Merge commit**, not squash. The merge into `main` deploys the frontend (Vercel) and the backend (Render).
5. Optionally tag the release, for example `v0.1.0`.
6. Check the live deployment. The free backend may need about a minute to wake up.

One person is responsible for releases each sprint, so that two people never release at the same time.

**Hotfix (urgent production bug)**

1. Branch from `main`: `fix/BR-<issue>-<slug>`.
2. Open a PR into `main` with a fast review and green CI.
3. Right after it is merged, merge `main` back into `dev` (a PR from `main` to `dev`) so the two branches do not diverge.

Outside real emergencies, bug fixes go through `dev` like any other change.

## CI and protection rules

A PR cannot be merged into `main` or `dev` unless both CI jobs pass, so broken code never reaches the shared branches.

**CI** (`.github/workflows/ci.yml`) runs on every pull request and on pushes to `main` and `dev`.

| Job | What it runs |
| --- | --- |
| `backend` | Installs `requirements.txt`, then `ruff check .` and `pytest` against a throwaway Postgres |
| `frontend` | `npm ci`, `npm run lint`, `npm run build` (the build also type-checks) |

**Rulesets**

| Rule | `main` | `dev` |
| --- | --- | --- |
| Pull request required | Yes | Yes |
| Status checks `backend` and `frontend` | Required | Required |
| Approvals | 0 for now, 1 once the team has joined | 0 for now, 1 once the team has joined |
| Merge method | Merge commit (release PRs) | Squash only |
| Force push and deletion | Blocked | Blocked |

If CI fails, open the failed job in the Actions tab, read the first red step, fix it on your branch and push again. Never merge around a red check.

When a new check is added to the workflow, add it to both rulesets under Required status checks.

## Secrets and security

A secret that reaches Git must be treated as leaked, even in a private repository, because anyone with access can read the history.

**Never commit**

- `.env` and `.env.local` files, passwords, API keys, tokens, database URLs, OAuth client secrets, the Qdrant Cloud key, the Gemini key.
- Generated or local folders: `.venv`, `node_modules`, `.next`, Docker volumes.

**What is committed instead**

- `backend/.env.example` and `frontend/.env.example`: variable names with safe placeholder values only. If you add a variable to the code, add it to the matching `.env.example` in the same PR.
- Real values live in each developer's local `.env`, in the team password manager, and in the Render, Vercel and GitHub Actions secret settings.

**Habits**

- Read `git status` before every `git add .` and `git commit`.
- `NEXT_PUBLIC_` variables are visible in the browser, so they never hold a secret.
- Never paste a key in chat, an issue, a PR or a screenshot.

**If a secret leaks**

1. Revoke or rotate it immediately in the provider's dashboard (Qdrant Cloud, Google Cloud, Neon, Gemini).
2. Update the new value in the password manager, Render, Vercel and local `.env` files.
3. Tell the team. Deleting the commit is not enough, because the old value stays in the history.

## Cheat sheet and checklist

A task is done when the PR is merged into `dev` with every box below ticked.

```text
Branch  : feature/BR-42-scan-progress   (from dev)
Commit  : feat(scan): add per-shop progress polling
PR      : feat(scan): add per-shop progress polling   -> base dev, squash merge
Release : PR dev -> main, merge commit, deploys to production
Hotfix  : fix/BR-n-slug from main -> PR into main -> merge main back into dev
```

**Definition of Done for a PR**

- [ ] The code follows the team conventions and the commit and branch names above.
- [ ] `ruff check .` and `pytest` pass locally; `npm run lint` and `npm run build` pass for frontend changes.
- [ ] Tests cover new business logic, with the verdict engine first.
- [ ] CI is green and the branch has no conflicts with `dev`.
- [ ] The PR template is filled in, with screenshots for UI changes, and links the issue with `Closes #<n>`.
- [ ] At least one teammate has reviewed it, once approvals are required.
- [ ] No secrets, `.env` files, debug prints or hardcoded URLs were added.
- [ ] `.env.example` is updated when a variable was added.
- [ ] Loading, error and empty states exist for new UI, and it works at 375, 768 and 1280 px.
- [ ] Migrations are made with Alembic only and tested upgrade and downgrade locally.
- [ ] The branch is deleted after the squash merge.