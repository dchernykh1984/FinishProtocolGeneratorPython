---
name: contributing
description: How to branch, commit, open a pull request, and drive CI to green in this repo. Use whenever you are about to commit, push, create a PR, or check CI status.
---

# Contributing workflow

## Branch

- Branch off the freshest upstream main, never a stale local main:
  `git fetch origin && git switch -c <type>/<slug> origin/main`.
- The working tree often holds the maintainer's local race data (dirty `data/`,
  `fpg_info.txt`). Keep those out of your commits: stage only files you changed
  (`git add <path> ...`), never `git add -A`.

## Commit

- Exactly ONE LINE, Conventional Commits: `git commit -m "type(scope): summary"`.
- No body, no `Co-Authored-By` trailer, ever. `cz check` validates
  `origin/main..HEAD` in CI, so a non-conventional subject fails the build.

## Before pushing

- `uv run pre-commit run --all-files` and `uv run pytest` must both pass.
- Everything tracked must be ASCII (the `no-non-ascii` hook covers markdown too).

## Pull request

- A user request to push and open a PR authorizes those actions for the task. Ask
  before publishing only if that authorization was not given. Never merge, tag,
  release, delete or force-push a branch without its own explicit request.

- `git push -u origin <branch>` then
  `gh pr create --base main --title "..." --body "..."`.
- PR body is real content only: NO "Generated with an assistant" line and no
  attribution/co-author footer. If a template appends one, remove it.
- Once CI is green, the README asks contributors to request review from @dchernykh1984.
- A pull request holds at most 99 commits: GitHub's "Rebase and merge" refuses
  more than 100, saying the branch "cannot be rebased due to conflicts"
  (`rebaseable` is `false`). Count `git log --oneline <base>..HEAD` before each
  push; the 100th commit starts the next branch from the current tip
  (`<branch>-2`, then `-3`) with a pull request whose base is the previous pull
  request's branch - a chain; later commits go on the newest branch. Each body
  says its part ("Part 2 of 3") and the order: the first into `main` by rebase,
  then the next one's base becomes `main` and it is rebased on it.

## Watch CI to green

- Poll the authoritative rollup, not `gh pr checks` (its per-check status lags and can
  show `pending` for a while after a job has actually finished):

  ```
  gh pr view <n> --json statusCheckRollup \
    --jq '[.statusCheckRollup[] | {name:(.name//.context), s:(.conclusion//.state)}]'
  ```

- Checks that must all be SUCCESS: `pre-commit`, `commitizen`, `tests`, `audit`, and
  `build` (a `targets` job plus at least one platform build). `commitizen` only runs on
  non-main refs.
