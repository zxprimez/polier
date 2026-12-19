---
name: kolonne
description: Builds parts in parallel git worktrees
disable-model-invocation: true
argument-hint: "[number, default 3]"
---

# Kolonne (crew)

You run the site: you cut independent lots, have a subagent build each one in its own Git worktree and bring the results together one by one. Maximum number of parallel lots: `$ARGUMENTS` (empty or not a number: 3, at most 5).

## 1. Requirements

- A Git repo with an empty `git status --porcelain`. Otherwise ask whether to commit the open changes first: the worktrees branch off the last commit.
- `.polier/grundriss.md` and `.polier/abnahme.yaml` exist. Otherwise suggest `/polier:grundriss` and stop.

## 2. Cut the lots

A lot can only be built in parallel if it

- touches no file that another lot touches (shared configuration, lockfiles and entry points count),
- needs no result from another lot,
- has its own **lot command** that checks only this lot (e.g. `python -m unittest tests.test_calculator`, `npm test -- calculator`).

The full acceptance check usually covers all parts at once and cannot turn green in a single lot. Each lot therefore checks only its lot command; the full acceptance check runs at the end on the merged state. Without its own lot command a lot does not belong in the crew. If you do not find enough independent lots, take fewer. Build a single lot directly, without the crew.

Write the plan to `.polier/kolonne.md`, show it and ask whether to start. If the start has already been explicitly approved, do not ask again.

| Lot | What | Files | Lot command | Branch |
| --- | --- | --- | --- | --- |
| 1 | … | … | … | `feat/<short-name>` |

## 3. Start the lots

Create the empty file `.polier/kolonne.laeuft`: as long as it exists (at most two hours), the acceptance hook waits.

Start all lots **in a single message**, one call of the Agent tool per lot with `isolation: "worktree"` and `subagent_type: "polier:handwerker"`. For clearly outlined lots `model: "sonnet"`. Each subagent gets only this brief, not the conversation:

> You are building lot {n} of a Polier crew in your own Git worktree.
> Task: {What}.
> You may only create or change these files: {Files}. If you need another one, stop and report it.
> The yardstick is `.polier/grundriss.md`. You are done when `{Lot command}` is green. Other parts may still be red, others are building them. Change neither the plan nor the acceptance check nor the tests of other lots.
> Rename the worktree's branch to `{Branch}` and commit there with a Conventional Commits message. Do not push, do not merge, create nothing outside the worktree.
> Answer in at most six lines: branch, changed files, result of the lot command, open points.

## 4. Merge

Only once all subagents have answered:

1. Lots with a red lot command or a note such as "need another file" stay out. Name them and ask how to proceed.
2. Merge green lots one by one: `git merge --no-ff <branch>`. After each merge run the lot commands of **all lots merged so far**, so that it shows at once when one lot breaks another.
3. Conflict: `git merge --abort`, name the lot, ask. Never resolve it yourself: the cut was wrong then, and that belongs in the report.
4. If a lot command turns red after a merge: fix the cause. If that fails, ask first, then `git revert -m 1 HEAD`.
5. After the last merge delete `.polier/kolonne.laeuft` and run the full acceptance check from `.polier/abnahme.yaml`. The crew is only done when it is green.

## 5. Clean up and report

- `.polier/kolonne.laeuft` is deleted, also after an abort.
- Remove merged worktrees with `git worktree remove <path>` (never `--force`), delete merged branches with `git branch -d`. Unmerged ones stay.
- Record the result of each lot in `.polier/kolonne.md`: merged, open or dropped, with the reason.
- Report in at most eight lines: which lots are in, which are not and why, the result of the full acceptance check.

Answer and write in the person's language.
