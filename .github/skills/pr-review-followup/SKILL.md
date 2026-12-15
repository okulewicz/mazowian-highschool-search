---
name: pr-review-followup
description: Request Copilot Lite review for pull requests and address substantive feedback.
---

# Copilot Lite review follow-up

1. Once the PR is ready and its required CI checks pass, verify its repository,
   base and exact current head SHA. List all pages of
   `GET /repos/{owner}/{repo}/pulls/{pull_number}/reviews` and identify Copilot
   reviews using `is_copilot_code_review` or the Copilot reviewer identity.
   Compare each review's `commit_id` with the current head; a review of an
   older head is not evidence that the current head was reviewed. Also check
   pending Copilot review requests, including
   `GET /repos/{owner}/{repo}/pulls/{pull_number}/requested_reviewers`.
2. If a submitted Copilot review exists for that exact head, read its result
   and individual threads instead of requesting another. Check
   `copilot_code_review_effort` when available: do not claim Lite was verified
   if the effort is different or unknown; report that limitation rather than
   requesting a duplicate. If a Copilot review request is pending, wait for
   its result without submitting another request. If the review state or head
   cannot be verified, report the blocker rather than guessing.
3. Only when no current-head review or pending request exists, recheck the
   head and request Copilot code review at **Lite** effort, not the account
   default. GitHub's documented API is
   `POST /repos/{owner}/{repo}/pulls/{pull_number}/copilot-code-review`
   with `{"review_effort":"lite"}`; see the
   [REST documentation](https://docs.github.com/en/rest/pulls/copilot-code-review).
   Record the request and observed head; verify the review's `commit_id` when
   it arrives, since the head can change while a request is being submitted.
   A 409 means pending or already requested: re-read the review/request status
   and wait; do not start duplicate effort.
   If Lite is unavailable, unauthorized, rate-limited, or out of quota, report
   the actual failure instead of silently requesting a different effort level.
4. Wait for the review, then read the review and its individual threads.
   Address substantive findings, or send them to the authoring subagent in
   the same task. Fix each valid finding or explain with evidence why it does
   not apply; respond to the corresponding review threads.
5. Verify fixes, explanations and relevant checks. Re-read the head and repeat
   this process after an actual head change; only then document a changed head
   and request another review when needed. Never claim an uncompleted review
   passed. Merge only with the owner's authorization and without bypassing
   required checks or approvals. Follow `issue-workflow` for merge and issue
   closure.
