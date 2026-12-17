# Repository instructions (map)

Read only what the task needs; every file below is on-demand.

- Always: `.github/copilot-instructions.md` (rules), then load the
  `issue-workflow` skill (`.claude/skills/issue-workflow/SKILL.md`) when
  starting development work.
- Product or boundary changes: `ARCHITECTURE.md`, then
  `components/<component>/ARCHITECTURE.md` of each affected component only.
- OTP routing, transfer costs, itinerary ranking: `docs/routing-calibration.md`.
- Scrapers, transport sources, attribution, publishing data:
  `docs/data-licensing.md`.
- Running the stack, deployment, geocoder, tests: `docs/local-deployment.md`,
  `docs/full-local-build.md`, `docs/release-deployment.md`.
- Asking the owner anything: `.github/instructions/open-questions.instructions.md`.
- Notable changes: add to `CHANGELOG.md` under `Unreleased`.
