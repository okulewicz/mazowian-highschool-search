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

Name branches by topic, e.g. `copilot/<short-topic>`. One PR per branch; follow
the repository PR template if one exists.
