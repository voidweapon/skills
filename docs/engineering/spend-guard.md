## What it does

`spend-guard` adds a credit meter and budget guard to the current GitHub Copilot [session](https://www.aihero.dev/ai-coding-dictionary/session). The bundled `copilot-spend.py` reads local Copilot usage events, lets the agent mark a task baseline, report task credits, and enforce a ceiling. It can also settle a finished task into a CSV ledger.

Its defining constraint is that every number comes from local usage data. It never estimates; if the script cannot find the session, it says so.

## When to reach for it

Type `/spend-guard` or ask to start spending tracking, set a task budget, or settle the current task. The [agent](https://www.aihero.dev/ai-coding-dictionary/agent) also reaches for it when the user says to start tracking after a named skill such as `implement` or `tdd`.

## Prerequisites

A GitHub Copilot session with local `~/.copilot/session-state/<session>/events.jsonl` data and Python 3. The script lives beside the skill.

## The guard

The core loop is mark, report, then settle. Mark a baseline before the task starts; report the task delta with a budget; settle and clear the baseline at the end.

Do not run `--live` without `--for` during a task. It refreshes until interrupted and blocks the turn. Use `--status --budget N` for a one-off report, or `--live --for N --budget N` when the user explicitly asks to watch for a fixed time.

## Common questions

**Why is the number larger than expected?** The task baseline was not marked, so the reported total includes earlier history in the same session. Mark before the task starts.

**Where is the baseline stored?** In `.copilot-spend-marks.json` beside the script. The repository ignores that local state file.

**What if the script cannot find a session?** It reports `NO_SESSION`. Ask the user to send a message in the session and try again.

**Does a settlement close the task?** No. It only records usage. The main flow still follows its own completion and review steps.

## It's working if

- The reported number matches the script output and distinguishes task credits from session history.
- A budget shows its usage and `OVER=yes` stops new substantive work.
- Settling writes a ledger row and clears the task baseline.

## Where it fits

`spend-guard` is a session companion to the main flow, not a step in it. It can run alongside [implement](https://aihero.dev/skills-implement), [tdd](https://aihero.dev/skills-tdd), and [code-review](https://aihero.dev/skills-code-review). When unsure which skill fits, use [ask-matt](https://aihero.dev/skills-ask-matt).
