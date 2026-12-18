---
name: send-review
description: 'Send an issue body, plan, or implementation to DSH external review through the .review-git file channel. Use when the user says 送审, 把 issue#xx 的正文送审, 送审方案 #xx, 送审实现 #xx, 交给外部评审, or runs /send-review (plan #xx / impl #xx / implementation #xx). Never call MCP tools and do not read repository workflow docs first.'
---

# Send to DSH external review

Use this skill whenever the user wants to send something for external review (any natural phrasing: 送审, 送审方案 #83, 把issue#83的正文送审, 送审实现 #83, 交给外部评审, etc.).

## Hard constraints

- **Do not call MCP tools** (`external_review_plan`, `external_review_implementation`, `external_review_status`, `dsh-review-bridge`).
- **Do not read** `AGENTS.md`, `docs/agents/issue-tracker.md`, `docs/agents/workflows/Bliss.IssueDoRReview.md`, `docs/agents/workflows/Bliss.CommitProtocol.md`, `CODING_STANDARDS.md`, `ticket.md`, or any review template before sending. Sending is a protocol operation, not a code change; the reviewer will do its own reading.
- **Do not** check worktree status, dependencies, DoR, or linked issues first.
- Only write the files listed below under `.review-git/issues/#<issue>/...`. Do not modify `review.md`, `state.json`, `snapshots/`, `requests/`, `pending-review.json`, or `policy.json`.
- Write atomically (temp file + rename).

## Steps

- When `/to-spec` or `/to-tickets` has just published an issue and asks for its Gate A review, send that **published issue body exactly as-is** using the Gate A issue-body path below. Do not ask the user again and do not rewrite the spec during this step.
1. Determine `<issue>` from the user text; if absent, infer from the current branch/recent conversation; ask only if still ambiguous.
2. Determine gate:
   - Gate A: 方案/计划/需求/issue 正文/“Gate A”/“方案评审”
   - Gate B: 实现/代码改动/“Gate B”/“实现评审”
   - Slash-command arguments:
     - `/send-review plan #83` / `/send-review 方案 #83` → Gate A
     - `/send-review impl #83` / `/send-review implementation #83` / `/send-review 实现 #83` → Gate B
     - `/send-review #83` without a gate word → infer from the conversation; if ambiguous, ask one short question.
3. Gate A (方案评审):
   - Source:
     - User says issue body send (`把issue#83的正文送审` etc.): get the body with `gh issue view 83 --json body --jq .body` (or `gh issue view 83`), and write it **as-is** to `.review-git/issues/#83/plan/plan.md`.
     - User says send the current plan: write the full current plan from the conversation (or the existing `.review-git/issues/#<issue>/plan/plan.md` if that is what the user is pointing at) to `plan.md`. If the user says “按 issue 起草/整理成方案”, write a full plan using the Gate A template from the global instructions instead of the raw issue body.
     - If no plan content is available at all, ask the user for it; do not invent a plan.
   - Compute `planHash = sha256(plan.md UTF-8 bytes)` (e.g. `shasum -a 256 .review-git/issues/#83/plan/plan.md`).
   - Write `.review-git/issues/#83/plan/request.json`:

     ```json
     {"version":1,"issue":83,"kind":"plan","label":"#83 方案评审","planHash":"<hash>","requestedBy":"copilot","requestedAt":"<ISO8601>"}
     ```

4. Gate B (实现评审):
   - Do not write a diff or a summary.
   - Read `.review-git/issues/#<issue>/plan/state.json`; if it has `headAtApproval`, use that as `base` (Gate A 批准时的 HEAD). If absent, use the task-start `HEAD` or the base the user gave; do not use merge-base or a later HEAD unless it is the agreed base.
   - Use that state's `planHash` for the request; Gate A must already be `closed` + `PASS`.
   - Write `.review-git/issues/#83/implementation/request.json`:

     ```json
     {"version":1,"issue":83,"kind":"implementation","label":"#83 实现评审","base":"<任务开始 HEAD 或 Gate A 批准 HEAD>","planHash":"<已批准 plan.md 的 sha256>","requestedBy":"copilot","requestedAt":"<ISO8601>"}
     ```

   - `base` is fixed for the task; if unknown, use the task-start `HEAD` or the Gate A approval `HEAD`; do not use merge-base or a later HEAD unless it is the agreed base.
5. Report to the user: the file path written and that DSH will pick it up within about 10 seconds. Stop. Do not call any review tool and do not do further repository workflow reading.
