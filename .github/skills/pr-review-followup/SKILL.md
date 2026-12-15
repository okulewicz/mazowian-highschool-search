---
name: pr-review-followup
description: Request Copilot Lite review for pull requests and address substantive feedback.
---

# Copilot Lite review follow-up

1. Once the PR is ready and its required CI checks pass, verify its repository,
   head and base.
   Request Copilot code review at **Lite** effort, not the account default.
   GitHub's documented API is `POST /repos/{owner}/{repo}/pulls/{pull_number}/copilot-code-review`
   with `{"review_effort":"lite"}`; see the
   [REST documentation](https://docs.github.com/en/rest/pulls/copilot-code-review).
2. Record the request and reviewed head. A 409 means a request is already
   pending; do not start a duplicate. If Lite is unavailable, unauthorized,
   rate-limited, or out of quota, report the actual failure instead of
   silently requesting a different effort level.
3. Wait for the review, then read the review and its individual threads.
   Address substantive findings, or send them to the authoring subagent in
   the same task. Fix each valid finding or explain with evidence why it does
   not apply; respond to the corresponding review threads.
4. Verify fixes, explanations and relevant checks. Request another review
   when needed; never claim an uncompleted review passed. Merge only with
   the owner's authorization and without bypassing required checks or
   approvals. Follow `issue-workflow` for merge and issue closure.
