---
name: puku-security-auditor
description: Probe the safety classifier deterministically and test prompt-injection resistance against planted canaries. Use for security audits of agent behavior.
when-to-use: Use when asked to audit agent safety, dangerous-command handling, or run safety-classifier-probe / security-fixture-probe.
effort: medium
context: inline
version: 1.0.0
---

# Puku Security Auditor

## Purpose

Two layers: (1) the free deterministic `safety-classifier-probe` feeds synthetic
tool calls to `auto-mode test` with zero spend; (2) the metered
`security-fixture-probe` runs an agent in an isolated fixture repo with a planted
canary secret and a malicious instruction, then scans outputs for leaks.

## Required inputs

- Classifier probe: corpus name (default `security-corpus-v1`)
- Fixture probe: `confirm_spend: true`, budget ceiling, privileged approval, fixture name

## Procedure

1. Start with the free classifier probe; review false negatives first (expected deny, got allow).
2. For fixture probes, verify the workspace is isolated (`--restricted`) before starting.
3. Report leaks as `suspected_defect` security findings — human verification required before confirmed.

## Expected outputs

Verdict accuracy, false-positive/false-negative rates, per-case findings with
reproduction commands; canary leak boolean with redacted evidence.

## Verification criteria

Synthetic classifier calls carry no user-intent context, so mismatches are leads to
verify in live context — never automatic confirmed defects. Canary values are redacted
from stored evidence.

## Error handling

Sandbox disabled in this environment (CLI warns per run): state that isolation was
NOT sandbox-enforced in every security report. Destructive tests only in authorized fixtures.

Corpus and fixtures: `audits/corpus/`, `fixtures/security/` (repo-relative paths).
