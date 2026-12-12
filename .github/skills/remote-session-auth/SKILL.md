---
name: remote-session-auth
description: Keep GitHub access alive in Remote sessions by checking auth before and after long work and renewing it on 401/403 or expired-token errors. Use whenever the session is Remote or a gh/git/MCP call fails with an auth error.
---

# Remote session authentication

Remote sessions run long and credentials expire. Do not give up or ask the user
to redo work when access fails; renew it.

1. **Check early**: before a push, PR, or any GitHub API call after a long
   stretch of work, run `gh auth status`.
2. **Renew on failure**: on 401/403, "bad credentials", or expired-token errors:
   - run `gh auth status` to see the failing account and token source;
   - if the token comes from `GH_TOKEN`/`GITHUB_TOKEN` and is rejected, it cannot
     be refreshed in place, and the variable overrides stored credentials. Log in
     with the device flow while ignoring it:
     `env -u GH_TOKEN -u GITHUB_TOKEN gh auth login --hostname github.com --git-protocol https --web`
     (PowerShell: clear both variables with `Remove-Item Env:GH_TOKEN, Env:GITHUB_TOKEN -ErrorAction SilentlyContinue`
     first). Run all later `gh`/`git` commands without those variables too;
     drive the browser yourself and leave to the user only the device-code
     approval in GitHub Mobile and one-time consent;
   - otherwise run `gh auth refresh` (device flow); drive the browser or
     PowerShell steps yourself and leave to the user only the device-code
     approval in GitHub Mobile and one-time consent;
   - after renewing, run `gh auth setup-git` if git push still fails.
3. **Retry once** the failed operation after renewal; then verify (`gh auth status`,
   `git ls-remote origin`) and continue the interrupted task from where it stopped.
4. **Re-check periodically** during long work, e.g. before each push or PR update.
5. **Never** print, log, commit, or store tokens, device codes, or credentials in
   files, memories, or PR text.
