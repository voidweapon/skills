## What it does

`send-review` sends a plan, issue body, or implementation to the DSH external reviewer through the local `.review-git` file channel. It writes only the request files; the DSH watcher picks them up and writes the review result back.

Its defining constraint is that it is a protocol action, not a coding step: it does not reread the repository's workflow docs or inspect the diff. It hands the requested object to an independent review [session](https://www.aihero.dev/ai-coding-dictionary/session) and stops.

## When to reach for it

Type `/send-review plan #42` to send a plan or issue body for Gate A, or `/send-review impl #42` to send the current implementation for Gate B. The [agent](https://www.aihero.dev/ai-coding-dictionary/agent) also reaches for it when the user asks to send something for external review, and after [to-spec](https://aihero.dev/skills-to-spec) or [to-tickets](https://aihero.dev/skills-to-tickets) publishes an issue in a repository with the bridge.

Reach for [code-review](https://aihero.dev/skills-code-review) instead when you want a local review of a diff against a fixed point.

## Prerequisites

The repository must have a `.review-git/` review bridge at its root and the DSH review watcher must be running. Without that local bridge, the request has nowhere to go.

## Two gates

| You send | Files written | Review object |
| --- | --- | --- |
| Gate A | `plan/request.json` and `plan/plan.md` | The plan text or issue body |
| Gate B | `implementation/request.json` | The base-to-worktree change, frozen into a snapshot |

For Gate B, `base` is the task start HEAD or the Gate A approval HEAD. The approved `planHash` comes from the Gate A state.

## Common questions

**Does it use MCP?** No. It writes local files under `.review-git/issues/#<issue>/`; no MCP or network call is made.

**Why does the skill not read `AGENTS.md` first?** Sending is a protocol operation, not a code change. The reviewer reads the repository guidance itself.

**Should I edit the plan while the review is running?** No. Changing the object makes the review stale. Wait for the state file to leave `reviewing` and then read the result.

**What does the agent report back?** The request file path and that DSH will pick it up within about ten seconds. The review result appears later in `.review-git/.../state.json` and `review.md`.

## It's working if

- The expected `request.json` exists under `.review-git/issues/#<issue>/`.
- The review state changes from `reviewing` to `reviewed`, `closed`, or another terminal status.
- The plan or snapshot hash in the state matches the object that was sent.

## Where it fits

`send-review` is the review gate on the main flow. [to-spec](https://aihero.dev/skills-to-spec) calls it after publishing a spec, [to-tickets](https://aihero.dev/skills-to-tickets) calls it for each new ticket, and Gate B sends an implementation after [implement](https://aihero.dev/skills-implement) finishes. When unsure which skill fits, use [ask-matt](https://aihero.dev/skills-ask-matt).
