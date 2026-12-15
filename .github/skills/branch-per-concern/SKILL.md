---
name: branch-per-concern
description: Choose branch and PR base by dependency, and keep one topic per branch. Use before creating a branch, committing, or pushing a fix.
---

# Branch per concern

A branch is a unit of isolated work with one topic and one PR.

- **Independent task**: new branch from the current `master`.
- **Depends on an open, unmerged PR**: branch from that PR's branch and open the
  PR against it (use `pr-stack`), or wait for the merge. Never copy its changes.
- **Follow-up or CI fix for an existing PR**: commit to that PR's branch only if
  it belongs to that PR's topic.
- **Different topic**: never add it to an existing branch, even if convenient.
  Create a new branch.

Before every commit, check `git diff --stat`: every changed file must trace to
the branch topic. Move strays to their own branch.

Name branches by issue and topic, e.g. `fix/123-short-topic` or
`feat/123-short-topic`; use another type when appropriate. Respect a
platform-managed branch name when it cannot be changed. One PR per branch;
follow the repository PR template if one exists.

When asked to clean up, confirm a branch's PR is merged and its current tip
matches the PR's last commit. Check open PR bases and heads, active worktrees,
and ongoing agents before deleting; never delete active or unmerged work.
Account for squash merges rather than relying only on commit ancestry. Use a
guard against branch changes between inspection and deletion.

Close an issue as completed only after checking its acceptance criteria against
the merged work. Add a comment identifying the resolving PR and any separate
follow-up; leave incomplete issues open.
