# Repository implementation guidance

Read [the main architecture](../ARCHITECTURE.md) before making product changes.
Then read `components/<component>/ARCHITECTURE.md` for every component affected
by the task. These briefs are the handoff documents for successive rounds.

- Respect the owner's seven component boundaries and the open-questions table.
  Ask for decisions that change scope or boundaries; choose ordinary technical
  details yourself and document them in the affected brief.
- Implement only the requested round. This repository starts as documentation
  and workflow scaffolding; do not assume working services or test commands.
- Keep comparison projects and home locations client-side only. Do not add
  accounts, project persistence on a server, or location-bearing telemetry.
- Pin the routing engine to the requested OTP v2.10 release line; verify its
  supported modes rather than silently replacing it or promising unsupported
  car/transit combinations.
- Use stable school IDs and explicit source, retrieval, year/edition, and schema
  metadata across data producers and consumers. Preserve unknown values.
- Honor source permissions and attribution. Test ingestion with small synthetic
  fixtures; CI must not scrape real websites or download regional datasets.
- Assume Ollama is available infrastructure-wide; do not add a model-hosting
  component. Validate any model-assisted extraction against schemas and source
  evidence, treat page content as untrusted, and mock model calls in CI.
  Never send private project data or home locations to the model endpoint.
- Validate external URLs, archives, scraped content, and imported JSON. Never
  commit credentials, personal project exports, downloaded datasets, or graphs.
- When introducing code, add focused tests, reproducible dependency locks,
  actual run/build/test instructions, and component-specific CI checks.
  Update both producer and consumer briefs when changing an interface.
- Keep scaffold checks distinct from application tests. Do not add no-op tests,
  Dockerfiles, or deployments that imply unimplemented features are working.
- Maintain `CHANGELOG.md` according to
  [Keep a Changelog 1.0.0](https://keepachangelog.com/pl/1.0.0/), recording
  notable changes under `Unreleased` and organizing them by the standard
  change categories.

## Task planning, branches, and parallel work

At the start of development work, use the `issue-workflow` skill in
`.claude/skills/issue-workflow/SKILL.md`. It coordinates the issue-to-deploy
workflow and the supporting skills below.

Branches are boundaries of work, not just places to push. Before starting a
multi-part request, use the `task-triage` skill. Then follow `branch-per-concern`
(one topic per branch and PR, base chosen by dependency) and `parallel-subagents`
(independent tasks go to separate subagents in separate worktrees). Use the
built-in `pr-stack` skill whenever work builds on an open, unmerged PR.

In Remote sessions, follow `remote-session-auth`: check and renew GitHub access
before pushes and on any authentication error instead of stopping.

For PRs, request Copilot code review at Lite effort and follow
`pr-review-followup`: the author addresses each substantive comment with a
fix or an evidence-based explanation. Do not silently substitute another
review level.

For versioned Docker deployments, follow `versioned-local-deploy`: use the
same version tag for the Git commit and images built from that exact commit.
When asked to clean up, preserve active work and follow the branch and issue
cleanup checks in `branch-per-concern`.

## Coding behavior (Karpathy guidelines)

Adapted from [karpathy-guidelines](https://github.com/multica-ai/andrej-karpathy-skills/blob/main/skills/karpathy-guidelines/SKILL.md)
(MIT license), based on Andrej Karpathy's observations on LLM coding pitfalls.
They favor caution over speed; use judgment for trivial tasks.

1. **Think before coding.** State assumptions explicitly. If several
   interpretations exist, present them rather than choosing silently. Mention
   simpler approaches and push back when warranted. **If you do not know,
   ask** rather than guess: stop, name what is unclear, and follow the
   open-questions protocol below.
2. **Simplicity first.** Write the minimum code that solves the problem: no
   unrequested features, single-use abstractions, speculative configurability,
   or error handling for impossible scenarios. If 200 lines could be 50, rewrite.
3. **Surgical changes.** Touch only what the request requires. Do not improve
   adjacent code, comments, or formatting; match existing style. Remove only
   imports/variables/functions your change orphaned; mention, don't delete,
   unrelated dead code. Every changed line should trace to the request.
4. **Goal-driven execution.** Turn tasks into verifiable goals (reproduce a bug
   with a test, then fix it; keep tests passing across a refactor). For
   multi-step work, state a brief plan with a verification for each step.

## Open questions

Owner decisions are tracked in the open-questions table in `ARCHITECTURE.md`.
Whenever you must ask the owner anything, follow the protocol in
`.github/instructions/open-questions.instructions.md`.
