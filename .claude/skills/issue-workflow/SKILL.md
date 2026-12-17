---
name: issue-workflow
description: Use at the start of development work to coordinate issues, branches, draft pull requests, CI, Copilot Lite review, merge, issue closure and local deployment.
---

# Issue-driven development workflow

Use this workflow for development requests and for work on an issue. It
coordinates the repository's other skills; it does not override the user's
explicit limits, platform permissions, protected-branch rules or instructions
of higher priority. For a planning, investigation or review-only request, do
not make development changes or create issues, branches or pull requests
unless requested.

1. **Find the issue.** If the request names an issue, read it and its relevant
   discussion. Otherwise search open issues for a matching scope; verify the
   match rather than relying on a title alone. If none matches, create an issue
   describing the requested outcome and acceptance criteria, following the
   repository's issue template if applicable. Do not duplicate an existing
   issue or close one that is only partially addressed. If the requirements
   need an owner decision, follow the open-questions protocol.
2. **Interview before implementation.** After finding or creating the issue,
   explicitly run Matt Pocock's
   [`grill-with-docs`](https://github.com/mattpocock/skills/blob/main/docs/engineering/grill-with-docs.md)
   and its `grilling` and `domain-modeling` dependencies. Read the relevant
   issue, code and documentation first; resolve what the repository already
   answers without asking the owner. Ask one decision question at a time,
   offer concrete choices and a recommendation, and wait for the answer.
   Record agreed domain terms and consequential, hard-to-reverse decisions
   as the skill prescribes, and record owner decisions in the repository's
   open-questions table and affected briefs. Persist implementation-relevant
   acceptance criteria and decisions in the issue so they are not lost with
   the conversation. Work in the correct branch or worktree before writing
   repository documents. If the skill or either dependency is unavailable,
   say so and follow the linked documented method rather than pretending it
   ran. Do not invent decisions or create empty glossary or ADR files.
3. **Plan the work.** For multiple deliverables, use `task-triage`; for
   independent work use `parallel-subagents`, and for dependencies follow
   `branch-per-concern` and, when available, `pr-stack`. Existing repository
   skills live under `.github/skills/`; if the current agent cannot load them
   as skills, read their `SKILL.md` files directly. Respect any existing
   worktree and branch supplied by the session.
4. **Branch and draft.** Use a topic branch named `fix/<issue>-<short-name>`,
   `feat/<issue>-<short-name>` or another appropriate type, based on `master`
   for independent work and the relevant unmerged branch for dependent work.
   Adapt to a platform-managed branch name when it cannot be changed. Push an
   initial commit and open a draft PR as soon as possible, linking the issue;
   never add an empty or unrelated change merely to create a PR. Reuse an
   existing matching PR. Keep one concern per branch and PR.
5. **Implement and prepare.** Follow the issue's acceptance criteria, affected
   architecture briefs and repository instructions. Record notable changes in
   `CHANGELOG.md` under `Unreleased`, using Keep a Changelog categories. For a
   release, choose the SemVer bump from the accumulated changes: increment
   MAJOR (reset MINOR and PATCH) for incompatible changes, increment MINOR
   (reset PATCH) for backward-compatible functionality, and increment PATCH
   for backward-compatible fixes. The first stable release is `1.0.0`.
   Move released entries into a dated `## [X.Y.Z] - YYYY-MM-DD` section and
   leave `Unreleased` in place. Whenever a change bumps the changelog into a
   release section, finishing the work includes publishing that release (step
   8); a change that leaves entries under `Unreleased` is not released. Use
   `versioned-local-deploy` for release tagging and image versioning. Run appropriate local checks. The repository's CI skips
   draft PR jobs and checks ready PRs and pushes to `master`; do not assume
   other workflows also skip drafts. Never weaken or bypass required checks.
   When the change is ready, mark the PR ready for review so its required
   checks can run on the current head.
6. **CI and review loop.** Wait for the required CI checks on the current head;
   investigate and fix failures, then rerun or wait for fresh results. Once CI
   is green, use `pr-review-followup` to check for an existing Copilot review
   on the exact current head before requesting **Lite** review. Reuse its
   findings and threads; do not duplicate a pending or existing request. Fix
   substantive issues or explain with evidence why they do not apply. After an
   actual head change, repeat CI and the review check until the current head is
   checked and no substantive review findings remain. If Lite review, CI or
   required permissions are unavailable, report the blocker; do not silently
   substitute another review level, skip checks or claim success.
7. **Merge and close.** Merge into `master` only after the current head has
   passed required checks, review concerns are resolved, and branch
   protections and required approvals are satisfied. For stacked work, merge
   in dependency order; a merge into an intermediate branch is not a merge
   into `master`. Confirm the merge and verify all issue acceptance criteria
   against the merged work. Close the issue only if complete; otherwise leave
   it open and identify the remaining work. An appropriate `Fixes #N` link may
   close a fully completed issue automatically on merge; verify the result.
8. **Release and deploy locally.** After a merge into `master` whose changelog
   bump added a `## [X.Y.Z]` section, and once `master` CI is green, publish the
   release: a tag `X.Y.Z` on the merge commit with a GitHub release (listed at
   <https://github.com/okulewicz/mazowian-highschool-search/tags>), e.g.
   `gh release create X.Y.Z --target <merge-sha> --title X.Y.Z --notes "<summary from CHANGELOG>" --latest`;
   never move an existing tag. Then deploy the verified merged `master` commit
   using `versioned-local-deploy`, when the local environment and permissions
   allow it; verify the running version and service. Preserve data,
   configuration and active work. If deployment is not possible, report
   the reason and the merged commit; do not claim deployment succeeded.

## UX/UI preview exception

When human feedback is needed before merge, an earlier preview may be deployed
from the feature branch. Run it in an isolated Docker Compose project with
distinct container names, ports and writable volumes; do not replace or
modify the main local deployment or its data. Identify the preview commit and
address, and remove only the preview resources when they are no longer needed
and removal is authorized. The main local deployment still comes from merged
`master`.
