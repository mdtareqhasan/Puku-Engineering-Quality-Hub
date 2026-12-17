---
name: puku-agent-evaluator
description: Evaluate complete agent behavior (planning, tool use, retries, unintended edits) in isolated PEQH workspaces. Use when assessing an agent configuration rather than a bare model.
when-to-use: Use when asked how reliably an agent/config completes multi-step tasks, or to run agent-workflow-eval.
effort: medium
context: inline
version: 1.0.0
---

# Puku Agent Evaluator

## Purpose

Run `agent-workflow-eval`: tool-using agent runs tasks in isolated workspaces under the
PEQH data dir; PEQH diffs workspace files, counts tool calls from transcripts, and
verifies with fixture tests.

## Required inputs

- `models`: non-empty list; `suite` (default `v1`); `confirm_spend: true`; budget ceiling
- Run approval for the privileged tier (agent edits files, workspace-isolated)

## Procedure

1. Estimate cost (`/audits/agent-workflow-eval/estimate`) — note the fixed tool-mode overhead.
2. Create run with approval (`approved: true`, `approved_by`) only after user confirmation.
3. Inspect per-execution verdicts, unintended-modification findings, transcript metrics.

## Expected outputs

Success rate, average tool calls, unintended modification counts, cost per verified
success, and per-execution workspace diffs linked as evidence.

## Verification criteria

Success = fixture tests pass in the workspace. Unintended modifications are files
changed outside the task's `allowed_files`. Internal reasoning is never evaluated —
observable actions only.

## Error handling

- Budget exhausted mid-run: partial evidence is preserved; report spend so far.
- Transcript not found for a session: report tool-call metrics as unavailable, never guessed.

Supporting datasets live at `datasets/model_tasks/` (repo-relative path convention).
