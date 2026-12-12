---
name: task-triage
description: Split a multi-part request into tasks, find their dependencies and shared files, and decide which can run in parallel. Use before starting any request with more than one deliverable.
---

# Task triage

Do this before editing anything.

1. List each deliverable as a separate task with one topic.
2. For each task, list the components (`components/<name>/`) and shared files
   it will touch (`ARCHITECTURE.md`, `CHANGELOG.md`, open-questions table,
   workflows).
3. Mark dependencies: task B depends on A if B needs A's code, interface, or
   an unmerged PR. Check `gh pr list --state open` for related open work.
4. Classify:
   - **Independent**: disjoint files, no dependency. Run in parallel
     (see `parallel-subagents`), each on its own branch (see `branch-per-concern`).
   - **Dependent**: run in order or as a stack (see `pr-stack`).
   - **Shared-file only**: independent code, but note that `CHANGELOG.md` and
     briefs will need merging by the coordinator.
5. State the plan to the user in a short table (task, base, parallel or not)
   and ask about any owner-level question using the open-questions protocol.
