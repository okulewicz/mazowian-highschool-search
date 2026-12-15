---
name: parallel-subagents
description: Delegate independent tasks to separate subagents, each in its own git worktree and branch, and integrate the results. Use when task-triage finds two or more independent tasks.
---

# Parallel subagents

Use after `task-triage` marked tasks as independent.

1. Create one worktree and branch per task from the correct base
   (`git worktree add ../<topic> -b copilot/<topic> <base>`).
2. Start one subagent per task, in the background. Give each complete context:
   the task, the relevant `ARCHITECTURE.md` and component brief, the worktree
   path, files it may touch, the validation to run, and a clear stop condition.
   Tell it not to edit shared files (`CHANGELOG.md`, root `ARCHITECTURE.md`,
   open-questions table) beyond its own entries, and not to touch other branches.
3. Continue with independent work while they run; do not poll.
4. When each finishes, review its diff against the task, then run its checks.
5. Integrate: resolve shared-file entries (`CHANGELOG.md` under `Unreleased`,
   briefs for both producer and consumer) and follow `issue-workflow` for each
   branch's draft PR, readiness and merge.
6. Request Copilot Lite review for each PR using `pr-review-followup`. Send
   substantive feedback back to the authoring subagent to fix or rebut with
   evidence, then verify the outcome and checks before considering a merge.

Do not parallelize tasks that touch the same files or depend on each other;
use sequential work or `pr-stack` for those.
